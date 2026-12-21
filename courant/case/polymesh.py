"""OpenFOAM's polyMesh: the ASCII reader, the writer and the geometry OpenFOAM builds from it.

One implementation (TRD FLD-1, FLD-2, VER-7a), public so the gate can use it: the gate's cell
aspect ratio (`courant.case.mesh.polymesh_quality`), the field checks (the private field
package re-exports `Mesh`, `Patch`, `read_polymesh` and `write_polymesh` from here) and the
re-solve's cell count (through `cell_count`).

The layout is OpenFOAM's: internal faces first, each owned by its lower-numbered cell, boundary
faces grouped by patch after them. Geometry follows OpenFOAM's own construction:
- face area vectors and centres from triangles fanned about the points' average
  (`primitiveMesh::makeFaceCentresAndAreas`); a face of zero area keeps that average as its
  centre and has zero area, as OpenFOAM's does;
- cell volumes and centres from pyramids on each face, apex at the average of the cell's face
  centres (`primitiveMesh::makeCellCentresAndVols`).

The reader takes the files as an agent or a user left them, so every step is linear in the
file: comments are stripped with `str.find`, lists are delimited by a vectorised bracket depth
and split on their brackets, and no regular expression that can backtrack meets the file body.
A binary mesh (`format binary`, TRD FLD-7) is read only where the caller asks (`binary=True`):
each list as OpenFOAM writes it, its size in text and then `(`, the raw elements, `)` (or the size
alone for an empty list), the label and scalar widths and the byte order from the header's
`arch` line, never guessed; anything else is refused with a reason rather than half-read. A
caller that does not ask gets the refusal it always got. Each file is noted for the verdict's
manifest once its bytes are read, parsed or not (VER-14, `reads.reading`).

`neighbour` is read through `read_neighbour` alone. Under `mesh.neighbour_padding` (TRD VER-41,
`--checks next`) it is read as `polyMesh::initMesh` reads it: a list as long as `owner`, the
boundary faces padded with -1 as older writers wrote it, is cut at its first -1, and a negative
label left is refused (`init_mesh_neighbour`).
"""

from __future__ import annotations

import gzip
import re
import sys
import zlib
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path

import numpy as np

from courant.case.reads import reading, refuse_outside

#: OpenFOAM's `ROOTVSMALL` in double precision.
ROOTVSMALL = 1.0e-150
FILES = ("points", "faces", "owner", "neighbour", "boundary")
#: Faces per vectorised step of the face geometry.
_CHUNK = 65536


class UnsupportedFormat(ValueError):
    pass


# ------------------------------------------------------------------------------ geometry
@dataclass(frozen=True)
class Patch:
    name: str
    type: str
    start: int
    n: int
    #: A mapped patch's `sampleRegion` and `samplePatch` as its boundary entry writes them (a
    #: region interface, TRD VER-22), None where the entry has none.
    sample_region: str | None = None
    sample_patch: str | None = None


def cell_count(owner: np.ndarray, neighbour: np.ndarray, noted: int | None = None) -> int:
    """The number of cells as OpenFOAM derives it (`polyMesh::initMesh`): the highest cell label
    in the owner and neighbour lists, plus one. The `nCells` note in a header is text anyone can
    write, so it is never the count; a note that disagrees with the lists is refused."""
    top = int(max(np.max(owner, initial=-1), np.max(neighbour, initial=-1))) + 1
    if noted is not None and noted != top:
        raise ValueError(f"the owner header notes {noted} cells and the lists hold {top}")
    return top


def face_geometry(points: np.ndarray, faces) -> tuple[np.ndarray, np.ndarray]:
    """(centres, area vectors) of `faces` over `points`, as OpenFOAM builds them
    (`primitiveMesh::makeFaceCentresAndAreas`, the module docstring), vectorised by face size:
    the one construction, of a cell mesh's faces (`Mesh`) and of a finite-area mesh's faces,
    which are its polyMesh's (`faMesh::calcFaceCentres`; `courant.case.area_courant`)."""
    centres = np.empty((len(faces), 3))
    areas = np.empty((len(faces), 3))
    sizes = np.fromiter((len(f) for f in faces), dtype=np.int64, count=len(faces))
    chunks = [(n, idx[k:k + _CHUNK]) for n in np.unique(sizes)
              for idx in (np.nonzero(sizes == n)[0],) for k in range(0, len(idx), _CHUNK)]
    for n, idx in chunks:                     # in chunks, so the temporaries stay small
        p = points[np.stack([np.asarray(faces[i]) for i in idx])]       # (m, n, 3)
        if n == 3:
            areas[idx] = 0.5 * np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])
            centres[idx] = p.mean(axis=1)
            continue
        est = p.mean(axis=1)
        nxt = np.roll(p, -1, axis=1)
        tri_n = np.cross(nxt - p, est[:, None] - p)      # 2 x triangle area vectors
        tri_c = (p + nxt + est[:, None]) / 3.0
        sum_n = tri_n.sum(axis=1)
        mag = np.linalg.norm(sum_n, axis=1)
        real = mag >= ROOTVSMALL
        unit = np.zeros_like(sum_n)
        unit[real] = sum_n[real] / mag[real, None]
        w = np.einsum("mnk,mk->mn", tri_n, unit)
        c = est.copy()
        c[real] = (w[real, :, None] * tri_c[real]).sum(axis=1) / w[real].sum(axis=1)[:, None]
        centres[idx] = c
        areas[idx] = np.where(real[:, None], 0.5 * sum_n, 0.0)
    return centres, areas


@dataclass(frozen=True)
class Mesh:
    points: np.ndarray                  # (P, 3)
    faces: tuple[np.ndarray, ...]       # F faces, each an array of point indices
    owner: np.ndarray                   # (F,)
    neighbour: np.ndarray               # (F_internal,)
    boundary: tuple[Patch, ...] = field(default_factory=tuple)
    n_cells: int = 0

    def __post_init__(self):
        n = cell_count(self.owner, self.neighbour)
        if not self.n_cells:
            object.__setattr__(self, "n_cells", n)
        if len(self.owner) != len(self.faces):
            raise ValueError("owner must have one entry per face")
        if len(self.neighbour) > len(self.faces):
            raise ValueError("more neighbours than faces")

    @property
    def n_internal(self) -> int:
        return len(self.neighbour)

    @cached_property
    def _face_geometry(self) -> tuple[np.ndarray, np.ndarray]:
        """(centres, areas), vectorised by face size (`face_geometry`)."""
        return face_geometry(self.points, self.faces)

    @property
    def face_centres(self) -> np.ndarray:
        return self._face_geometry[0]

    @property
    def face_areas(self) -> np.ndarray:
        """Area vectors, pointing out of the owner cell."""
        return self._face_geometry[1]

    @cached_property
    def _cell_geometry(self) -> tuple[np.ndarray, np.ndarray]:
        fc, fa = self.face_centres, self.face_areas
        n = self.n_cells
        est = np.zeros((n, 3))
        count = np.zeros(n)
        np.add.at(est, self.owner, fc)
        np.add.at(count, self.owner, 1)
        ni = self.n_internal
        np.add.at(est, self.neighbour, fc[:ni])
        np.add.at(count, self.neighbour, 1)
        est /= np.maximum(count, 1)[:, None]

        vol = np.zeros(n)
        cen = np.zeros((n, 3))
        # owner side: area vector points out of the cell
        pv = np.einsum("ij,ij->i", fa, fc - est[self.owner]) / 3.0
        np.add.at(vol, self.owner, pv)
        np.add.at(cen, self.owner, pv[:, None] * (0.75 * fc + 0.25 * est[self.owner]))
        # neighbour side: area vector points into the cell
        nv = np.einsum("ij,ij->i", fa[:ni], est[self.neighbour] - fc[:ni]) / 3.0
        np.add.at(vol, self.neighbour, nv)
        np.add.at(cen, self.neighbour, nv[:, None] * (0.75 * fc[:ni] + 0.25 * est[self.neighbour]))
        with np.errstate(invalid="ignore", divide="ignore"):
            cen = np.where(vol[:, None] > 0, cen / vol[:, None], est)
        return cen, vol

    @property
    def cell_centres(self) -> np.ndarray:
        return self._cell_geometry[0]

    @property
    def cell_volumes(self) -> np.ndarray:
        return self._cell_geometry[1]

    def patch(self, name: str) -> Patch:
        for p in self.boundary:
            if p.name == name:
                return p
        raise KeyError(name)

    def interpolation_weights(self) -> np.ndarray:
        """OpenFOAM linear weights for internal faces: the owner's share of the face value."""
        ni = self.n_internal
        fc, fa = self.face_centres[:ni], self.face_areas[:ni]
        cp = self.cell_centres[self.owner[:ni]]
        cn = self.cell_centres[self.neighbour]
        dn = np.abs(np.einsum("ij,ij->i", cn - fc, fa))
        dp = np.abs(np.einsum("ij,ij->i", fc - cp, fa))
        total = dn + dp
        return np.where(total > 0, dn / np.where(total > 0, total, 1), 0.5)

    def face_skewness(self) -> np.ndarray:
        """checkMesh's skewness of every face, as v2406 computes it (TRD VER-7d).

        `polyMeshTools::faceSkewness` (src/OpenFOAM/meshes/polyMesh/polyMeshCheck/
        polyMeshTools.C), which `polyMesh::checkFaceSkewness` calls: an internal face by
        `primitiveMeshTools::faceSkewness`, a boundary face of a patch that is not coupled by
        `primitiveMeshTools::boundaryFaceSkewness` (src/OpenFOAM/meshes/primitiveMesh/
        primitiveMeshCheck/primitiveMeshTools.C). With Cpf the vector from the owner's centre to
        the face centre and d the one to the neighbour's centre (on a boundary face, n (n . Cpf)
        with n = normalised(A), which is zero for |A| < ROOTVSMALL, VectorSpaceI.H):

            sv = Cpf - ((A . Cpf) / ((A . d) + ROOTVSMALL)) d
            fd = max(c |d| + ROOTVSMALL, max over the face's points |sv/(|sv| + ROOTVSMALL) . (p - Cf)|)
            skewness = |sv| / fd,     c = 0.2 inside, 0.4 on a boundary

        On a face of zero area d is zero and its points have no extent across Cpf, so fd is
        the floor ROOTVSMALL and the skewness is |Cpf| / 1e-150: a distance over the guard
        against division by zero, not a measure of the face. A coupled patch's faces use the
        neighbour across the coupling, which this does not read: callers refuse such a mesh."""
        fc, fa, cc = self.face_centres, self.face_areas, self.cell_centres
        own, nei, ni = self.owner, self.neighbour, self.n_internal
        nf = len(self.faces)
        cpf = fc - cc[own]
        d = np.empty((nf, 3))
        d[:ni] = cc[nei] - cc[own[:ni]]
        mag = np.linalg.norm(fa[ni:], axis=1)
        normal = np.zeros((nf - ni, 3))
        real = mag >= ROOTVSMALL
        normal[real] = fa[ni:][real] / mag[real, None]
        d[ni:] = normal * np.einsum("ij,ij->i", normal, cpf[ni:])[:, None]
        coef = np.full(nf, 0.4)
        coef[:ni] = 0.2
        along = np.einsum("ij,ij->i", fa, cpf) / (np.einsum("ij,ij->i", fa, d) + ROOTVSMALL)
        sv = cpf - along[:, None] * d
        mag_sv = np.linalg.norm(sv, axis=1)
        sv_hat = sv / (mag_sv + ROOTVSMALL)[:, None]
        fd = coef * np.linalg.norm(d, axis=1) + ROOTVSMALL
        sizes = np.fromiter((len(f) for f in self.faces), dtype=np.int64, count=nf)
        for n in np.unique(sizes):
            idx = np.nonzero(sizes == n)[0]
            for k in range(0, len(idx), _CHUNK):      # in chunks, as `_face_geometry` does
                part = idx[k:k + _CHUNK]
                p = self.points[np.stack([np.asarray(self.faces[i]) for i in part])]
                reach = np.abs(np.einsum("mk,mpk->mp", sv_hat[part], p - fc[part][:, None]))
                fd[part] = np.maximum(fd[part], reach.max(axis=1))
        return mag_sv / fd


# ------------------------------------------------------------------------------ reading
def strip_comments(text: str) -> str:
    """`//` and `/* */` comments removed, in one forward pass (no regular expression)."""
    out, i, n = [], 0, len(text)
    a = b = -2                       # the next `//` and `/*` at or after i; -1 when there is none
    while i < n:
        # Each search runs again only once i has passed its last answer, so the whole pass is
        # linear: re-searching from every i is quadratic on "/*/*/*..." with no `//` in it.
        if a != -1 and a < i:
            a = text.find("//", i)
        if b != -1 and b < i:
            b = text.find("/*", i)
        j = min(x for x in (a, b, n) if x >= 0)
        out.append(text[i:j])
        if j == n:
            break
        if j == a:
            k = text.find("\n", j)
            i = n if k < 0 else k
        else:
            k = text.find("*/", j + 2)
            i = n if k < 0 else k + 2
    return "".join(out)


_HEADER_ENTRY = re.compile(r"(\w{1,64})[ \t]+([^;\n]{0,256});")


def _body(path: Path, binary: bool = False) -> tuple[str, dict]:
    """(the text after the FoamFile header, the header's entries). Comments removed; binary
    refused, unless `binary` (a file whose entries are text in either format: `boundary`). A
    `.gz` file is read decompressed, as OpenFOAM reads it."""
    if path.suffix == ".gz":            # as OpenFOAM reads a compressed file (IFstream)
        # Decompressed to the bound the mesh reader holds a mesh's files to on disk: a small
        # file can decompress to gigabytes (T-FOLLOWUP-MINORS, T-ENERGY-BALANCE's minors).
        from courant.case import mesh

        bound = mesh.POLYMESH_MAX_BYTES
        with gzip.open(path, "rt", errors="replace") as fh:
            raw = fh.read(bound + 1)
        if len(raw) > bound:
            raise ValueError(f"{path.name} decompresses past the reader's "
                             f"{bound // 2**20} MiB bound")
    else:
        raw = path.read_text(errors="replace")
    text = strip_comments(raw)
    header: dict = {}
    k = text.find("FoamFile")
    if k >= 0:
        a, b = text.find("{", k), text.find("}", k)
        if 0 <= a < b:
            header = {key: val.strip().strip('"')
                      for key, val in _HEADER_ENTRY.findall(text[a + 1:b])}
            text = text[b + 1:]
    if header.get("format", "ascii") != "ascii" and not (binary and header["format"] == "binary"):
        raise UnsupportedFormat(f"{path.name} is {header.get('format')}: convert it with "
                                "`foamFormatConvert` (binary polyMesh is not read in this version)")
    return text, header


# ------------------------------------------------------------------------------ binary (FLD-7)
_SPACE = re.compile(rb"[ \t\r\n\f\v]+")
_SIZE = re.compile(rb"[0-9]{1,15}(?![0-9])")
#: One header statement, `keyword value;`, the keyword where a statement starts (`x-format` is
#: not `format`), the value a quoted string (which may hold `;`, as `arch` does) or a word list.
_STATEMENT = re.compile(r'[ \t\r\n]*([A-Za-z_][A-Za-z0-9_]{0,63})[ \t]+("[^"\n]{0,256}"|[^";\n{}]{1,256}?)'
                        r'[ \t]*;')
#: Bytes a text file may hold: a binary `boundary` is text, and one holding anything else is not
#: what OpenFOAM writes there.
_NOT_TEXT = re.compile(rb"[^\t\n\r\f\v\x20-\x7e]")


def parse_arch(arch) -> tuple[list[str], dict[str, str]]:
    """The header's `arch` line, `"LSB;label=32;scalar=64"`, as (its words without `=`, its
    `key=value` pairs): the one reading of the line, for the mesh and the field reader alike."""
    parts = [p.strip() for p in str(arch).strip().strip('"').split(";") if p.strip()]
    return [p for p in parts if "=" not in p], dict(p.split("=", 1) for p in parts if "=" in p)


def _widths(arch: str | None, path: Path) -> tuple[np.dtype, np.dtype]:
    """(the label dtype, the scalar dtype) a binary file's `arch` says it was written with: LSB,
    each width 32 or 64 bits, each said once. Anything else is refused, never guessed: OpenFOAM
    takes a size the line leaves out from the build that reads it, which the gate is not, and it
    converts widths but never byte order, so an `MSB` file is read by the solver as its own
    host's order (refused, as the field reader refuses it, and on a big-endian host)."""
    if sys.byteorder != "little":
        raise UnsupportedFormat(f"{path.name} is binary, read here only on a little-endian host")
    if arch is None:
        raise UnsupportedFormat(f"{path.name} is binary with no `arch` line, so the sizes of its "
                                "labels and scalars are not known")
    order, sizes = parse_arch(arch)
    said_once = all(str(arch).count(f"{k}=") == 1 for k in ("label", "scalar"))
    if (order != ["LSB"] or set(sizes) != {"label", "scalar"} or not said_once
            or sizes["label"] not in ("32", "64") or sizes["scalar"] not in ("32", "64")):
        raise UnsupportedFormat(f"{path.name} is binary written as `arch \"{arch}\"`, which is "
                                "not read (LSB, labels and scalars of 32 or 64 bits)")
    return np.dtype(f"<i{int(sizes['label']) // 8}"), np.dtype(f"<f{int(sizes['scalar']) // 8}")


@contextmanager
def inflating(path) -> Iterator[None]:
    """While `path` is read, a `.gz` cut short (`EOFError`) or corrupt (`zlib.error`) raises a
    `ValueError`, as a file that does not parse: not read. The one rule for a `.gz` that does not
    inflate, of the mesh reader (`_raw`), its cost bounds (`mesh.polymesh_bytes`,
    `mesh._over_bounds`) and the area Courant number's reads (`courant.case.area_courant`)."""
    try:
        yield
    except (EOFError, zlib.error) as exc:       # cut short or corrupt: not read, a ValueError
        raise ValueError(f"{Path(path).name} cannot be decompressed: {exc}") from None


def _raw(path: Path) -> bytes:
    """The file's bytes; a `.gz` one decompressed, to the bound `_body` holds it to."""
    if path.suffix != ".gz":
        return path.read_bytes()
    from courant.case import mesh

    bound = mesh.POLYMESH_MAX_BYTES
    with inflating(path), gzip.open(path, "rb") as fh:
        raw = fh.read(bound + 1)
    if len(raw) > bound:
        raise ValueError(f"{path.name} decompresses past the reader's {bound // 2**20} MiB bound")
    return raw


def _skip(raw: bytes, i: int) -> int:
    """The index of the first byte at or after `i` that is neither white space nor in a comment."""
    n = len(raw)
    while i < n:
        m = _SPACE.match(raw, i)
        if m:
            i = m.end()
        elif raw.startswith(b"//", i):
            k = raw.find(b"\n", i)
            i = n if k < 0 else k + 1
        elif raw.startswith(b"/*", i):
            k = raw.find(b"*/", i + 2)
            i = n if k < 0 else k + 2
        else:
            break
    return i


def _header_close(raw: bytes, i: int) -> int:
    """The index of the `}` that closes a header opened at `i`, past comments; -1 when none. One
    forward pass: each search runs again only once the scan has passed its last answer, as in
    `strip_comments`."""
    n, j = len(raw), i + 1
    a = b = c = -2
    while j < n:
        if a != -1 and a < j:
            a = raw.find(b"//", j)
        if b != -1 and b < j:
            b = raw.find(b"/*", j)
        if c < j:
            c = raw.find(b"}", j)
            if c < 0:
                return -1
        first = min(x for x in (a, b, c) if x >= 0)
        if first == c:
            return c
        k = raw.find(b"\n", first) if first == a else raw.find(b"*/", first + 2)
        j = n if k < 0 else k + (1 if first == a else 2)
    return -1


def _statements(text: str) -> dict | None:
    """A header's entries as OpenFOAM writes them, `keyword value;` one after another and nothing
    else; None when the text is not only that (a keyword inside another word, a comment, a
    keyword said twice: the gate would take one entry and OpenFOAM's dictionary another)."""
    out: dict = {}
    i = 0
    while True:
        m = _STATEMENT.match(text, i)
        if not m:
            break
        key, val = m.group(1), m.group(2).strip()
        if key in out:
            return None
        out[key] = val[1:-1] if val.startswith('"') else val
        i = m.end()
    return out if not text[i:].strip() else None


def _binary_file(path: Path) -> tuple[dict, str | None, int, bytes] | None:
    """(the header's entries, its `arch`, the index after its `}`, the bytes) when the file opens
    with a FoamFile header that says `format binary`; None for a file whose header does not
    mention binary, which the text reader then reads or refuses as it always has. A header that
    mentions binary and is not plain `keyword value;` statements is refused: the gate and the
    solver might not take the same format, or the same widths, from it."""
    raw = _raw(path)
    i = _skip(raw, 0)
    if not raw.startswith(b"FoamFile", i):
        return None
    i = _skip(raw, i + len(b"FoamFile"))
    if raw[i:i + 1] != b"{":
        return None
    close = _header_close(raw, i)
    if close < 0:
        return None
    text = raw[i + 1:close].decode("ascii", errors="replace")
    header = _statements(text)
    if header is None:
        if b"binary" in raw[i + 1:close]:
            raise UnsupportedFormat(f"{path.name} is binary with a header OpenFOAM does not "
                                    "write (a keyword repeated or inside another word, a "
                                    "comment): which format and sizes the solver read is not known")
        return None
    if header.get("format") != "binary":
        return None
    return header, header.get("arch"), close + 1, raw


def _binary_list(raw: bytes, i: int, dtype: np.dtype, per: int, what: str,
                 bound=None) -> tuple[np.ndarray, int]:
    """(the elements, the index after the list) of the binary list at or after `i`: its size,
    then `(`, size x `per` elements of `dtype`, `)`; a size of 0 alone, as OpenFOAM writes an
    empty list. `bound(size)` raises before a byte of the payload is looked at. Every element is
    copied out of `raw` (`astype` in the callers), so nothing keeps the file's bytes alive."""
    i = _skip(raw, i)
    m = _SIZE.match(raw, i)
    if not m:
        raise ValueError(f"{what}: a binary list without its size")
    n = int(m.group())
    if bound is not None:
        bound(n)
    j = _skip(raw, m.end())
    if n == 0:
        return np.zeros(0, dtype=dtype), j
    if raw[j:j + 1] != b"(":
        raise ValueError(f"{what}: no `(` after the binary list's size {n}")
    close = j + 1 + n * per * dtype.itemsize
    if close >= len(raw) or raw[close] != 0x29:
        raise ValueError(f"{what}: a binary list of {n} does not end at its `)`")
    return np.frombuffer(raw, dtype=dtype, count=n * per, offset=j + 1), close + 1


def _binary_end(raw: bytes, i: int, what: str) -> None:
    if _skip(raw, i) != len(raw):
        raise ValueError(f"{what}: content after its binary list")


def _outer_list(text: str, start: int = 0) -> tuple[int, str, int]:
    """(the count written before it, the contents, the index after it) of the first top-level
    `N ( ... )` list at or after `start`. Raises on a list that is not closed."""
    a = text.find("(", start)
    if a < 0:
        raise ValueError("no list")
    count = text[start:a].split()
    if not count or not count[-1].isdigit():
        raise ValueError("a list without its size")
    tail = np.frombuffer(text[a:].encode("ascii", errors="replace"), dtype=np.uint8)
    at = np.flatnonzero((tail == 40) | (tail == 41))         # every bracket, nothing else
    depth = np.cumsum(np.where(tail[at] == 40, 1, -1))
    closed = np.flatnonzero(depth == 0)
    if not closed.size:
        raise ValueError("unbalanced parentheses in polyMesh list")
    end = a + int(at[closed[0]])
    return int(count[-1]), text[a + 1:end], end + 1


def _labels(text: str) -> np.ndarray:
    n, inner, _ = _outer_list(text)
    out, inside, _ = _numbers(inner, np.int64)
    if inside.any() or len(out) != n:
        raise ValueError(f"a list of {n} holds {len(out)} labels")
    return out


def _text(path: Path, binary: bool) -> tuple[str, dict]:
    """`_body` for a file `_binary_file` did not take: under `binary`, a refusal says the binary
    file's layout is not one that is read, not that binary is never read."""
    try:
        return _body(path)
    except UnsupportedFormat as exc:
        if not binary:
            raise
        raise UnsupportedFormat(f"{path.name} is binary, laid out as OpenFOAM does not write it "
                                "(text before its FoamFile header, or a header not closed)") from exc


def _label_list(path: Path, binary: bool = False) -> np.ndarray:
    """A `labelList` file (`owner`, `neighbour`), ascii or, when `binary`, binary."""
    found = _binary_file(path) if binary else None
    if found is None:
        return _labels(_text(path, binary)[0])
    _, arch, at, raw = found
    label, _ = _widths(arch, path)
    values, at = _binary_list(raw, at, label, 1, path.name)
    _binary_end(raw, at, path.name)
    return values.astype(np.int64)


def read_labels(path: str | Path, *, binary: bool = False) -> np.ndarray:
    """One `labelList` file of a polyMesh (`owner`, `neighbour`), plain or `.gz`; a binary one
    only when `binary` (FLD-7), else refused with `UnsupportedFormat`. Noted for the manifest
    once its bytes are read (VER-14)."""
    return _read(Path(path), lambda p: _label_list(p, binary))


#: Whether `neighbour` is read as `polyMesh::initMesh` reads it (`mesh.neighbour_padding`, TRD
#: VER-41, behind `--checks next`): set by `as_init_mesh` where the mode is known (the ingest's
#: case reader, the verdict, `courant preflight`, `courant spec`). None, outside every one: what
#: the default mode gives (`shrinks_padding`), so a promotion turns it on for every reader.
_INIT_MESH: ContextVar[bool | None] = ContextVar("courant_neighbour_padding", default=None)


@contextmanager
def as_init_mesh(on: bool) -> Iterator[None]:
    """The `neighbour` readers within read as `polyMesh::initMesh` does when `on`
    (`enabled(NEIGHBOUR_PADDING, checks)`); off, the list as the file holds it."""
    token = _INIT_MESH.set(bool(on))
    try:
        yield
    finally:
        _INIT_MESH.reset(token)


def shrinks_padding() -> bool:
    """Whether the readers here run under `mesh.neighbour_padding` (`as_init_mesh`), else what
    the default mode gives."""
    on = _INIT_MESH.get()
    if on is None:
        from courant.verify.checks import NEIGHBOUR_PADDING, enabled

        return enabled(NEIGHBOUR_PADDING)
    return on


def init_mesh_neighbour(owner: np.ndarray, neighbour: np.ndarray, *,
                        on: bool | None = None) -> np.ndarray:
    """`neighbour` as v2406's `polyMesh::initMesh` reads it (src/OpenFOAM/meshes/polyMesh/
    polyMeshInitMesh.C), when `on` (None: `shrinks_padding()`). A list as long as `owner` is the
    older writers' padded form: "For backward compatibility ... shrink to remove the -1s padding",
    cut at its first -1 whatever follows. Then a negative label left is initMesh's FatalError
    ("Illegal cell label"), raised as a ValueError. A shorter list is never shrunk. Off, the list
    as read (numpy then reads a -1 as the last cell). The one rule; asked by `read_neighbour`."""
    if not (shrinks_padding() if on is None else on):
        return neighbour
    if len(neighbour) == len(owner):
        pad = np.flatnonzero(neighbour == -1)
        if len(pad):
            neighbour = neighbour[:pad[0]]
    bad = np.flatnonzero(neighbour < 0)
    if len(bad):
        raise ValueError(f"Illegal cell label {int(neighbour[bad[0]])} in neighbour addressing "
                         f"for face {int(bad[0])}")
    return neighbour


def read_neighbour(path: str | Path, owner: np.ndarray, *, binary: bool = False) -> np.ndarray:
    """A polyMesh's `neighbour` file, plain or `.gz` (binary only when `binary`, FLD-7), read as
    the solver reads it beside its `owner` (`init_mesh_neighbour`, TRD VER-41). The one reader of
    `neighbour`: the mesh reader's, the spec's as-run mesh's and the resolution floor's. Noted
    for the manifest once its bytes are read (VER-14)."""
    return init_mesh_neighbour(owner, read_labels(path, binary=binary))


def read_points(path: str | Path, *, binary: bool = False, max_n: int | None = None) -> np.ndarray:
    """A polyMesh `points` file, (P, 3); a binary one only when `binary` (FLD-7). More than
    `max_n` points is refused from the list's size, before it is parsed. Noted (VER-14)."""
    return _read(Path(path), lambda p: _points(p, max_n, binary))


def read_faces(path: str | Path, *, binary: bool = False,
               max_faces: int | None = None) -> tuple[np.ndarray, ...]:
    """A polyMesh `faces` file, each face its point labels; a binary one only when `binary`
    (FLD-7). More than `max_faces` faces is refused from the list's size. Noted (VER-14)."""
    return _read(Path(path), lambda p: _faces(p, max_faces, binary))


def _read(path: Path, parse):
    with reading(path):
        return parse(path)


_BLANK = str.maketrans("()", "  ")


def _numbers(inner: str, dtype) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(every number of a list's contents in order, whether each lies inside an item's brackets,
    how many numbers each item holds), once the brackets are checked to open and close in turn
    (no nesting, nothing left open). Vectorised: no Python object per number or per character,
    so the cost is linear and the memory a few arrays (a token list took gigabytes at the
    cost bound)."""
    import warnings

    raw = np.frombuffer(inner.encode("ascii", errors="replace"), dtype=np.uint8)
    opens, closes = np.flatnonzero(raw == 40), np.flatnonzero(raw == 41)
    if len(opens) != len(closes) or (len(opens) and (
            (opens >= closes).any() or (opens[1:] <= closes[:-1]).any())):
        raise ValueError("unbalanced or nested items")
    word = ~np.isin(raw, np.frombuffer(b" \t\r\n\f\v()", dtype=np.uint8))
    starts = np.flatnonzero(word & ~np.concatenate(([False], word[:-1])))
    if not len(starts):                                 # an empty list (no internal faces)
        return np.zeros(0, dtype=dtype), np.zeros(0, dtype=bool), np.zeros(len(opens), int)
    with warnings.catch_warnings():
        warnings.simplefilter("error")                 # a token numpy cannot read raises
        values = np.fromstring(inner.translate(_BLANK), dtype=dtype, sep=" ")
    if len(values) != len(starts):
        raise ValueError("a token that is not a number")
    item = np.searchsorted(opens, starts, side="right") - 1
    inside = (item >= 0) & (starts < closes[np.maximum(item, 0)]) if len(opens) else \
        np.zeros(len(starts), dtype=bool)
    counts = np.bincount(item[inside], minlength=len(opens))
    return values, inside, counts


def _points_bound(max_n: int | None):
    def bound(n: int) -> None:
        if max_n is not None and n > max_n:
            raise ValueError(f"points: {n} points, above the bound of {max_n}")
    return bound


def _points(path: Path, max_n: int | None = None, binary: bool = False) -> np.ndarray:
    found = _binary_file(path) if binary else None
    if found is not None:
        _, arch, at, raw = found
        _, scalar = _widths(arch, path)
        values, at = _binary_list(raw, at, scalar, 3, "points", _points_bound(max_n))
        _binary_end(raw, at, "points")
        return values.astype(np.float64).reshape(-1, 3)
    n, inner, _ = _outer_list(_text(path, binary)[0])
    _points_bound(max_n)(n)
    if inner.count("(") != n:                           # before parsing: the count is cheap
        raise ValueError(f"points: a list of {n} holds {inner.count('(')}")
    values, inside, counts = _numbers(inner, float)
    if len(counts) != n or not inside.all() or (counts != 3).any():
        raise ValueError("points: the list does not hold its count of 3-vectors")
    return values.reshape(n, 3)


def _compact(offsets: np.ndarray, flat: np.ndarray) -> tuple[np.ndarray, ...]:
    """The faces of a `faceCompactList`, once its two lists agree: the offsets start at 0, rise
    by at least 3 (a face has three points or more) and end at the flat list's size. The one
    check, for the ascii and the binary list alike."""
    if (len(offsets) < 1 or offsets[0] != 0 or offsets[-1] != len(flat)
            or (np.diff(offsets) < 3).any()):
        raise ValueError("faces: the compact lists disagree")
    return tuple(np.split(flat, offsets[1:-1]))


def _faces_bound(max_faces: int | None):
    def bound(offsets_n: int) -> None:
        if max_faces is not None and offsets_n - 1 > max_faces:
            raise ValueError(f"faces: {offsets_n - 1} faces, above the bound of {max_faces}")
    return bound


def _faces(path: Path, max_faces: int | None = None,
           binary: bool = False) -> tuple[np.ndarray, ...]:
    found = _binary_file(path) if binary else None
    if found is not None:
        header, arch, at, raw = found
        if header.get("class") != "faceCompactList":
            raise UnsupportedFormat(f"{path.name} is binary and a {header.get('class')}: only a "
                                    "faceCompactList, as OpenFOAM writes a polyMesh, is read")
        label, _ = _widths(arch, path)
        offsets, at = _binary_list(raw, at, label, 1, "faces", _faces_bound(max_faces))
        flat, at = _binary_list(raw, at, label, 1, "faces")
        _binary_end(raw, at, "faces")
        return _compact(offsets.astype(np.int64), flat.astype(np.int64))
    text, header = _text(path, binary)
    if header.get("class") == "faceCompactList":
        offsets_n, offsets_text, after = _outer_list(text)
        _faces_bound(max_faces)(offsets_n)
        flat_n, flat_text, _ = _outer_list(text, after)
        offsets, i1, _ = _numbers(offsets_text, np.int64)
        flat, i2, _ = _numbers(flat_text, np.int64)
        if i1.any() or i2.any() or len(offsets) != offsets_n or len(flat) != flat_n:
            raise ValueError("faces: the compact lists disagree")
        return _compact(offsets, flat)
    n, inner, _ = _outer_list(text)
    if max_faces is not None and n > max_faces:
        raise ValueError(f"faces: {n} faces, above the bound of {max_faces}")
    if inner.count("(") != n:                           # before parsing: the count is cheap
        raise ValueError(f"faces: a list of {n} holds {inner.count('(')}")
    values, inside, counts = _numbers(inner, np.int64)  # size(labels) size(labels) ...
    sizes = values[~inside]
    if len(counts) != n or len(sizes) != n or (sizes != counts).any() or (counts < 3).any():
        raise ValueError("faces: an item's size does not match its labels")
    return tuple(np.split(values[inside], np.cumsum(counts)[:-1]))


def _boundary(path: Path, binary: bool = False) -> tuple[Patch, ...]:
    text, header = _body(path, binary)
    if header.get("format") == "binary" and _NOT_TEXT.search(_raw(path)):
        raise UnsupportedFormat(f"{path.name} is binary and holds raw bytes: a boundary is read "
                                "only when its entries are text, as OpenFOAM writes them")
    _, inner, _ = _outer_list(text)
    out = []
    for chunk in inner.split("}")[:-1]:
        name, sep, block = chunk.partition("{")
        if not sep or not name.split():
            raise ValueError("boundary: a patch without a name")
        kv = dict(_HEADER_ENTRY.findall(block))
        out.append(Patch(name=name.split()[-1], type=kv.get("type", "patch").strip(),
                         start=int(kv["startFace"]), n=int(kv["nFaces"]),
                         sample_region=_word(kv.get("sampleRegion")),
                         sample_patch=_word(kv.get("samplePatch"))))
    return tuple(out)


def _word(raw: str | None) -> str | None:
    """A boundary entry's word value, unquoted, or None where it is absent or empty."""
    if raw is None:
        return None
    word = raw.strip().strip('"').strip()
    return word or None


def read_boundary(path: str | Path, *, binary: bool = False) -> tuple[Patch, ...]:
    """One `polyMesh/boundary` file's patches, in order (the boundary flux's face counts, TRD
    VER-18; each patch's type and a mapped patch's `sampleRegion` and `samplePatch`, VER-22),
    plain or `.gz`; one whose header says binary only when `binary` (FLD-7). Noted for the
    manifest once its bytes are read (VER-14)."""
    return _read(Path(path), lambda p: _boundary(p, binary))


def noted_cells(path: Path) -> int | None:
    """The `nCells` an owner file's header notes, from its first 4 KiB (decompressed for a `.gz`),
    or None. The one reading of the note: the mesh reader's and the re-solve's."""
    refuse_outside(path)                # MCP-3
    with (gzip.open(path, "rb") if path.suffix == ".gz" else open(path, "rb")) as fh:
        m = re.search(rb"nCells:[ \t]*(\d{1,12})", fh.read(4096))
    return int(m.group(1)) if m else None


def read_polymesh(case_dir: str | Path, *, max_faces: int | None = None,
                  binary: bool = False) -> Mesh:
    """`constant/polyMesh` of a case. Raises `UnsupportedFormat` on a binary file unless `binary`
    (FLD-7; then on a binary file it cannot read as OpenFOAM wrote it), and `ValueError` (or
    `OSError`) on anything it cannot read whole, or on more than `max_faces` faces (checked from
    the faces list's own count, before it is parsed)."""
    d = Path(case_dir) / "constant" / "polyMesh"
    return _read_mesh(lambda name: d / name, max_faces, binary)


def read_polymesh_dir(directory: str | Path, *, max_faces: int | None = None) -> Mesh:
    """The mesh in one `polyMesh` directory, each of its five files plain or `.gz`
    (`reads.plain_or_gz`, the one rule): a region's mesh as the solver read it (TRD VER-22 (c),
    `courant.verification._flow_heat`). Raises as `read_polymesh` does."""
    from courant.case.reads import plain_or_gz

    d = Path(directory)
    return _read_mesh(lambda name: Path(plain_or_gz(str(d / name))), max_faces)


def _read_mesh(path, max_faces: int | None, binary: bool = False) -> Mesh:
    """The five files of one mesh, each at `path(name)`, every one bounded (`read_polymesh`)."""
    # A real mesh has fewer points than faces (a hex mesh about a third as many); twice the faces
    # bound leaves room for any of them and still bounds the parse.
    points = _read(path("points"), lambda p: _points(p, 2 * max_faces if max_faces else None,
                                                     binary))
    faces = _read(path("faces"), lambda p: _faces(p, max_faces, binary))
    owner = _read(path("owner"), lambda p: _label_list(p, binary))
    neighbour = read_neighbour(path("neighbour"), owner, binary=binary)       # VER-41
    boundary = _read(path("boundary"), lambda p: _boundary(p, binary))
    n_cells = cell_count(owner, neighbour, noted_cells(path("owner")))
    return Mesh(points=points, faces=faces, owner=owner, neighbour=neighbour,
                boundary=boundary, n_cells=n_cells)


# ------------------------------------------------------------------------------ writing
def _header(cls: str, obj: str, note: str = "") -> str:
    n = f'    note        "{note}";\n' if note else ""
    return ("FoamFile\n{\n    version     2.0;\n    format      ascii;\n"
            f"    class       {cls};\n{n}    location    \"constant/polyMesh\";\n"
            f"    object      {obj};\n}}\n\n")


def write_polymesh(mesh: Mesh, case_dir: str | Path) -> Path:
    """ASCII writer, used to make fixtures. Never pointed at a user's case."""
    d = Path(case_dir) / "constant" / "polyMesh"
    d.mkdir(parents=True, exist_ok=True)
    (d / "points").write_text(_header("vectorField", "points") + f"{len(mesh.points)}\n(\n"
                              + "".join(f"({float(x)!r} {float(y)!r} {float(z)!r})\n"
                                        for x, y, z in mesh.points) + ")\n")
    (d / "faces").write_text(_header("faceList", "faces") + f"{len(mesh.faces)}\n(\n"
                             + "".join(f"{len(f)}({' '.join(str(int(v)) for v in f)})\n"
                                       for f in mesh.faces) + ")\n")
    note = (f"nPoints:{len(mesh.points)}  nCells:{mesh.n_cells}  nFaces:{len(mesh.faces)}  "
            f"nInternalFaces:{mesh.n_internal}")
    (d / "owner").write_text(_header("labelList", "owner", note) + f"{len(mesh.owner)}\n(\n"
                             + "\n".join(str(int(v)) for v in mesh.owner) + "\n)\n")
    (d / "neighbour").write_text(_header("labelList", "neighbour", note)
                                 + f"{len(mesh.neighbour)}\n(\n"
                                 + "\n".join(str(int(v)) for v in mesh.neighbour) + "\n)\n")
    (d / "boundary").write_text(
        _header("polyBoundaryMesh", "boundary") + f"{len(mesh.boundary)}\n(\n"
        + "".join(f"    {p.name}\n    {{\n        type            {p.type};\n"
                  f"        nFaces          {p.n};\n        startFace       {p.start};\n    }}\n"
                  for p in mesh.boundary) + ")\n")
    return d

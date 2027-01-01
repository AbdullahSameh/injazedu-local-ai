# Contract: the media store (PF-M4a)

**Spec**: [../spec.md](../spec.md) · **The address**: [ingress.md](ingress.md)

The labels (K, P, R, N, L) are local to this contract. Nothing writes a file before CM-M2, and nobody can download one before CM-M3.

## K — Where a file is

- **K1** Its key is `tenants/{tenant_id}/media/{first two hex digits}/{sha256}`, built by `tenant_path()` (016 C3). It holds no name, type
  or extension. `message_attachments.storage_key` and `sha256` (CM-M1) hold it.
- **K2** The root is `/media`: the volume `media-data`, writable in `ai-worker`, read-only in `ai-control`, and mounted nowhere else.
  *Amended by CM-M2 (2026-12-30), 023 D-CM-54: writable in `ai-media`, and no longer mounted in `ai-worker`.*
- **K3** Folders are 755 and files 644, because the panel runs as another user. On the server the volume lies under Docker's own folder,
  which only root can enter.

## P — The port

`app/domain/platform/media.py`, with the local version in `app/infrastructure/media_store.py`:

```python
@dataclass(frozen=True)
class StoredMedia:
    storage_key: str
    sha256: str
    size_bytes: int

class MediaStore(Protocol):
    async def put(self, tenant_id: TenantId, chunks: AsyncIterator[bytes], *, max_bytes: int) -> StoredMedia: ...
    def open(self, tenant_id: TenantId, storage_key: str) -> BinaryIO: ...
```

- **P1** `put` writes into a temporary file of the same volume and computes the hash on the way. It raises `MediaTooLarge` at the first
  byte over `max_bytes`. An empty file is stored like any other.
- **P2** Then it flushes the file to disk and renames it to its key. A key that exists stays as it is. After any error the temporary file is
  removed, and no key appears.
- **P3** `open` raises `ValueError` for a key that is not exactly K1's form for that organisation, before it touches the disk.
- **P4** No method deletes. Erasure is PF-M6a's, which adds it with its own rules.
- **P5** A later version for S3-compatible storage (PD-14) has the same two methods and the same keys.

## R — The download

- **R1** `GET /admin/{organisation}/attachments/{id}`, in the panel's group for signed-in members, so the sign-in level and the
  organisation's context apply as on every page.
- **R2** In this order:

  | Condition | Answer |
  |---|---|
  | not signed in | the login page |
  | not a member of that organisation | 404 |
  | no such attachment in that organisation | 404 |
  | `MessageAttachmentPolicy::download` says no | 403 |
  | `download_state` is not `stored`, the key does not have K1's form for this organisation, or the file is missing | 404 |
  | otherwise | the file |

- **R3** `MessageAttachmentPolicy::download` answers **no to everyone, super admins included,** until CM-M3 gives it the permission of
  its inbox. The tests put a policy in its place that asks for the test permission `test_probe.use`.
- **R4** The headers: `Content-Disposition: attachment; filename="attachment-{id}.{ext}"`, `Content-Type: application/octet-stream`,
  `X-Content-Type-Options: nosniff`, `Content-Security-Policy: sandbox; default-src 'none'`, `Cache-Control: private, no-store`.
- **R5** `ext` comes from a short list by the stored type: `jpg`, `png`, `webp`, `pdf`, `ogg`, `mp3`, `mp4`. Everything else, HTML and SVG
  included, is `bin`.
- **R6** The file is streamed. The panel never loads it whole into memory.

## N — Never

- **N1** No file under a web root, and no link to a provider's own address.
- **N2** No key, name or type taken from a request.
- **N3** No file of one organisation through the address or the context of another.
- **N4** No file shown inside a page of the panel in this milestone.

## L — Limitations

- **L1** A worker that dies while writing leaves a temporary file. CM-M2's download job removes those older than a day.
  *Amended by CM-M2 (2026-12-30): `tidy_files`, once a day (023 `contracts/receiving.md` F9).*
- **L2** The volume is in no `pg_dump`. The provider's daily copy of the whole server holds it; PF-M0's own backup must include it before
  the pilot.
- **L3** Files are not encrypted on the disk, like the database.

# Contract: files and marked documents

**Requirements**: FR-1632…FR-1639, FR-1651 · **Decisions**: D-CM-86, D-CM-91, D-CM-102, D-CM-103, D-CM-105, D-CM-109 · **Amends**: 021 `media-store.md` R2–R4, N4; 023 `sending.md` U1

## V — What is shown

- **V1** Shown or played in the page:

  | Kind | Types, by the first bytes of the file | As |
  |---|---|---|
  | Picture, sticker | JPEG, PNG, WebP | a picture, at most 320 points high; pressed: large |
  | Voice, audio | Ogg, MP3, AAC, MP4 audio | a player |
  | Video | MP4 | a player |
  | everything else, SVG, HTML and PDF too | — | its name, size and "Download" |

- **V2** The page chooses the form by the stored type. The route then reads the first bytes itself: the type it answers with is **the one that the bytes say**, from this list, and never the announced one. If the bytes say nothing from the list, the
  answer is `application/octet-stream`, and the browser shows nothing.
- **V3** What a browser cannot show or play becomes a download link by itself: an old iPhone and Ogg, or a file that is not what it is called.
- **V4** A picture is asked for when it comes into view. It has a fixed place before, so that the text does not jump. Sound and video load only their beginning until somebody presses play.
- **V5** Files that are not there: pending, gone, not stored (page W4).

## R — The two addresses

- **R1** `GET /admin/{organisation}/attachments/{id}`: a customer's file. `GET /admin/{organisation}/sent-files/{id}`: the file of a reply, once it is in the media store. Both in the group for signed-in members.
- **R2** In this order:

  | Condition | Answer |
  |---|---|
  | not signed in | the login page |
  | not a member, or no such file in this organisation | 404 |
  | without `inbox.view`, or the feature is off | 403 |
  | marked, and the person may not open it (M3) | 403 |
  | not stored, a wrong key (021 K1), or missing | 404 |
  | otherwise | the file |

- **R3** Headers, always: `Content-Disposition: attachment` with a cleaned name, `X-Content-Type-Options: nosniff`, `Content-Security-Policy: sandbox; default-src 'none'`, `Cache-Control: private, no-store`. `Content-Type` by V2.
- **R4 The name:** what the customer called it, without a path, invisible and control characters, at most 100 characters, and always with the ending that belongs to the type of V2. If nothing is left, or the type is unknown: `attachment-812.bin`.
- **R5** A part of a file (`Range`) is answered for files that are not marked.
- **R6** The file is streamed. The panel never holds it in memory.

## M — Marks

- **M1** `mark_document`, for whoever has `inbox.reply`, in any conversation, for a customer's file only: "identity document" or "payment receipt".
- **M2** The next time anybody's page is drawn, a placeholder stands in its place, within 5 seconds in an open conversation. The picture is taken out of the page.
- **M3 Open** may: who has the conversation (working-together H), and who holds `inbox.marked_documents`. A super admin may.
- **M4** The route itself writes `document.opened` into the organisation's history, **before the first byte**, each time. If that cannot be written, nothing is given out.
- **M5** A marked file is always given whole: a request for a part gets all of it.
- **M6** Clear and change: only `inbox.marked_documents`. Changing no file, no name and no key.
- **M7** The picture opens in a window of its own above the page and is loaded only then. Closing removes it.

## U — Uploading

- **U1** Livewire's address takes a file from somebody who holds `inbox.reply` or `channels.manage` in an organisation. The act asks again, for the open one.
- **U2** nginx: 8 at a time from one internet address, 10 in all. The free disk is checked as before (5 GB and 10 %).
- **U3** The browser checks the ending and the size before it uploads, and says so. The server checks again by the content (023 U1–U3).
- **U4** A file that was chosen and not sent is removed by the daily tidying.

## N — Never

- **N1** No file that a browser could run: no HTML, no SVG, no PDF inside the page.
- **N2** No type, name or key taken from the request or from the announcement for the answer's `Content-Type`.
- **N3** No opening of a marked document without its entry in the history.
- **N4** No copy, small picture or preview of a file made by the server.
- **N5** No file of another organisation, by no address.

## L — Limitations

- **L1** Whoever saw a picture before it was marked may have saved it or taken a photo of the screen.
- **L2** An agent who gives a conversation away can no longer open its marked documents.
- **L3** Voice messages in Ogg play on iPhones only from iOS 18.4 on, by a secondary source (F177). Older ones get the download.
- **L4** A picture is loaded again each time its conversation is opened (D-CM-102).

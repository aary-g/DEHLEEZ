# Design decisions

Each entry gives the choice, the reason and what it costs.

## Server-rendered pages with HTMX

Django renders HTML, and HTMX swaps parts of the page. There is one codebase, one set of validation rules and no separate API to secure. Every form also works as a plain POST. The cost is less rich interaction than a JavaScript app would allow, which this product does not need.

## PostgreSQL everywhere

Development, tests and production use the same database. The rules depend on row locks (`SELECT ... FOR UPDATE`) and expression-based unique constraints, so testing on SQLite would prove little.

## Sign-in required by default

`LoginRequiredMiddleware` protects every view, and public views opt out. A forgotten decorator then fails closed.

## Outsiders get 404, not 403

Queries start from `for_user(user)`, so a record the user cannot access is never loaded. A 404 also avoids confirming that a tenancy exists. IDs are random UUIDs, but that is only a second layer: the membership check does the work.

## One tenant and one landlord per tenancy

Database constraints allow one member per role, which keeps "both sides agreed" unambiguous. Flatmates must choose one person to act for them.

## Invitation links

- **Only a SHA-256 of the token is stored**, so a leaked database contains no usable links. A fast hash is enough because the token has 256 random bits, unlike a password.
- **Opening a link does not use it.** Chat apps fetch links to build previews, so joining takes an explicit POST.
- **Accepting locks the tenancy row.** Two people using one link at the same moment are handled in turn, and the second is refused.
- **A new link cancels the previous one**, so there is at most one live link.

Whoever holds the link can join, so it must be sent privately. The property name and inviter's name are shown before joining, so the recipient knows what they are accepting.

## Money as integer paise

Whole numbers avoid floating-point rounding. Rupees appear only in the form and in display.

## Photos are decoded and re-encoded

- The file type comes from decoding the content, not from the filename or the browser's claim.
- Only pixels are written to a new JPEG. This drops GPS, camera details, comments and anything hidden after the image data, without a list of tags to maintain.
- Rotation and colour profile are applied to the pixels first, since both live in metadata.
- Dimensions are checked before decoding, to stop small files that expand to enormous images.

The cost is a slight quality loss and a stored file that differs from the original.

## The hash covers the stored file

SHA-256 is computed on the exact bytes written to storage, so the file can be checked later. Hashing the original upload would produce a value nobody could verify, because the original is not kept.

## Photos are served through Django

There is no public media URL. Each request passes the same membership check as the page. This uses more server time than direct storage links, but a copied photo address is useless to anyone else.

## Edits lock the inspection

Every change locks the inspection row and confirms that it is still a draft. This prevents an edit from landing while another request changes the status. Slow image processing happens before the lock is taken.

## A small state machine: draft, submitted, signed

The allowed status changes are one table on the `Inspection` model, and every status change goes through one function that checks it. Contents can change only in a draft. Changing something under review means reopening it, so clearing signatures happens in one obvious place instead of in every edit. The cost is one extra click to fix a typo.

## Signatures cover a hash of what the signer saw

The signing form carries the record hash from the page. The server locks the inspection, recomputes the hash and refuses if they differ. The hash covers the property, deposit, both parties, every item, every photo's fingerprint and the inspection's version number.

The version matters: if someone changes a note and changes it back, the contents match but the version does not, so an old page still cannot be used to sign.

## Two version numbers

- `Inspection.version` rises with any change and protects signing.
- `Item.version` rises with edits to that item and protects saving.

With only the inspection's version, one person editing the kitchen would block the other from editing the bedroom.

## Disputes block signing, and only their author can resolve them

Otherwise the other side could dismiss an objection and sign. If the two cannot agree, they can write both views in the item's note and then resolve the dispute. An item with an open dispute cannot be deleted.

## Corrections are separate rows

A signed item is never edited. A correction is a new row linked to it, with its author and time, and it does not affect the signed hash.

## Hash-chained audit log

Each event's hash covers its contents and the previous event's hash, so changing or removing an entry breaks every link after it.

- **Events share a transaction with their change.** Neither can exist without the other.
- **Each tenancy has its own chain**, so tenancies do not wait for each other. Within one, a row lock gives events their order.
- **A database trigger refuses updates and deletes**, which stops application bugs. A database administrator can remove the trigger, and the chain is there to expose that.

## Verification rebuilds the state from the log

Checking only the links would miss someone who edits an item directly and leaves the log alone. "Verify record" therefore replays the log and compares the result with the stored status, contents, signatures and corrections. It also re-hashes every photo file. Draft contents are not compared, since nobody has agreed to them yet.

What it cannot detect is a complete, consistent rewrite of the data and the chain. That needs a hash kept elsewhere, which is why the page shows one and can check a saved copy. A test documents this limit.

## Locks are always taken in the same order

Inspection first, then tenancy. A fixed order prevents two requests from each holding what the other needs.

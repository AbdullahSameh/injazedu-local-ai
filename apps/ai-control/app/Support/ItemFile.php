<?php

namespace App\Support;

use App\Models\Tenant;
use Illuminate\Support\Number;

/** A file in a conversation, as the page shows it to one person (CM-M3 FR-1633, FR-1637; specs/024 contracts/files.md V, M). */
final readonly class ItemFile
{
    private function __construct(
        /** Null if there is none to give, or none for this person. */
        public ?string $address,
        /** One of `ShownFile`'s. Null: only as a download. */
        public ?string $form,
        public ?string $name,
        public ?string $size,
        /** V5: why there is none. */
        public ?string $gone = null,
        /** One of `InboxWords::MARKS`. */
        public ?string $mark = null,
        /** Its number, if it is a customer's and can have a mark. */
        public ?int $number = null,
    ) {}

    /** @param object{attachment: int, mime_type: ?string, file_name: ?string, size_bytes: ?int, download_state: string, storage_key: ?string, sensitive_kind: ?string} $row */
    public static function ofCustomer(Tenant $tenant, object $row, bool $mayOpenMarked): self
    {
        $isThere = $row->download_state === 'stored' && ShownFile::at($tenant->getKey(), $row->storage_key) !== null;
        $isMarked = $row->sensitive_kind !== null;

        return new self(
            address: $isThere && (! $isMarked || $mayOpenMarked) ? self::address('attachments.download', $tenant, ['attachment' => $row->attachment]) : null,
            form: ShownFile::formOf($row->mime_type),
            name: $isMarked ? null : self::name($row->file_name), // M2: it may say whose document it is.
            size: $isThere ? self::size($row->size_bytes) : null,
            gone: $isThere ? null : __($row->download_state === 'stored' ? InboxWords::FILE_GONE : InboxWords::NO_FILE[$row->download_state]),
            mark: $row->sensitive_kind,
            number: $isThere || $row->download_state === 'pending' ? $row->attachment : null,
        );
    }

    /** @param object{id: int, media_storage_key: string, media_mime_type: ?string, media_file_name: ?string, media_size_bytes: ?int} $row */
    public static function ofReply(Tenant $tenant, object $row, string $state): self
    {
        $isThere = ShownFile::at($tenant->getKey(), $row->media_storage_key) !== null;

        return new self(
            address: $isThere ? self::address('sent-files.download', $tenant, ['reply' => $row->id]) : null,
            form: ShownFile::formOf($row->media_mime_type),
            name: self::name($row->media_file_name),
            size: self::size($row->media_size_bytes),
            gone: $isThere ? null : __(in_array($state, ['queued', 'sending'], true) ? InboxWords::NO_FILE['pending'] : InboxWords::FILE_GONE),
        );
    }

    /** @param array<string, int> $about */
    private static function address(string $route, Tenant $tenant, array $about): string
    {
        return route("filament.admin.{$route}", ['tenant' => $tenant] + $about, false);
    }

    private static function name(?string $called): ?string
    {
        return $called === null ? null : ShownText::file($called);
    }

    private static function size(?int $bytes): ?string
    {
        return $bytes === null ? null : Number::fileSize($bytes, maxPrecision: 1);
    }
}

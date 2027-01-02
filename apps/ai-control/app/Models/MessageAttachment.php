<?php

namespace App\Models;

use Illuminate\Database\Eloquent\Model;

/**
 * A file that a customer sent (CM-M1, `message_attachments`). The table is owned by Alembic, and the panel only reads it, except for the mark, which the
 * function `mark_document` sets (CM-M3). The model has no organisation scope: every query names its own (see `DownloadAttachment`).
 */
class MessageAttachment extends Model
{
    protected $table = 'message_attachments';

    public $timestamps = false;

    /** Where the file is, or null while there is none to give. `ShownFile` checks the form of the key. */
    public function storedKey(): ?string
    {
        return $this->download_state === 'stored' ? $this->storage_key : null;
    }

    /** An identity document or a payment receipt (specs/024 contracts/files.md M). */
    public function isMarked(): bool
    {
        return $this->sensitive_kind !== null;
    }
}

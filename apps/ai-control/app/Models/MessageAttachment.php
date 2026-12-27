<?php

namespace App\Models;

use Illuminate\Database\Eloquent\Model;

/**
 * A file that a customer sent or got (CM-M1, `message_attachments`). The table is owned by Alembic, and the panel only
 * reads it. The model has no organisation scope: every query names its own (see `DownloadAttachment`).
 */
class MessageAttachment extends Model
{
    protected $table = 'message_attachments';

    public $timestamps = false;

    /** R5 (specs/021 contracts/media-store.md): everything else, HTML and SVG included, is downloaded as `bin`. */
    private const EXTENSIONS = [
        'image/jpeg' => 'jpg',
        'image/png' => 'png',
        'image/webp' => 'webp',
        'application/pdf' => 'pdf',
        'audio/ogg' => 'ogg',
        'audio/mpeg' => 'mp3',
        'video/mp4' => 'mp4',
    ];

    /** The number, never the name that the sender gave it. */
    public function downloadName(): string
    {
        // WhatsApp writes a voice note's type as `audio/ogg; codecs=opus`.
        $type = strtolower(trim(explode(';', (string) $this->mime_type)[0]));

        return "attachment-{$this->id}.".(self::EXTENSIONS[$type] ?? 'bin');
    }

    /**
     * Where the file is, or null while there is none to give. The key must have the form of Python's `media_key()` for
     * the row's own organisation, so a wrong key in a row cannot open another organisation's file (K1).
     */
    public function storedKey(): ?string
    {
        $own = preg_match("~\\Atenants/{$this->tenant_id}/media/([0-9a-f]{2})/\\1[0-9a-f]{62}\\z~", (string) $this->storage_key);

        return $this->download_state === 'stored' && $own === 1 ? $this->storage_key : null;
    }
}

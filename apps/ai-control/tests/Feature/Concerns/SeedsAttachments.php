<?php

namespace Tests\Feature\Concerns;

use App\Models\Tenant;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Storage;

/**
 * `ai_control` may only read `message_attachments` (CM-M1), so a temporary copy stands in front of it, and goes with the
 * test's transaction. The files are in a temporary folder.
 */
trait SeedsAttachments
{
    protected function emptyAttachments(): void
    {
        DB::statement('DROP TABLE IF EXISTS pg_temp.message_attachments');
        DB::statement('CREATE TEMP TABLE message_attachments (LIKE public.message_attachments INCLUDING ALL)');
        Storage::fake('media');
    }

    protected function mediaKey(Tenant $tenant, string $content): string
    {
        $hash = hash('sha256', $content);

        return "tenants/{$tenant->id}/media/".substr($hash, 0, 2)."/{$hash}";
    }

    /** A stored file with its row. A null $content is a row whose file is missing. */
    protected function attachment(Tenant $tenant, ?string $content, array $row = []): int
    {
        $key = $this->mediaKey($tenant, $content ?? 'missing');
        if ($content !== null) {
            Storage::disk('media')->put($key, $content);
        }

        return DB::table('message_attachments')->insertGetId([
            'tenant_id' => $tenant->id, 'message_id' => 1, 'mime_type' => 'image/jpeg',
            'sha256' => basename($key), 'storage_key' => $key, 'download_state' => 'stored', ...$row,
        ]);
    }
}

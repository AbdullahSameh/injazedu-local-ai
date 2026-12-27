<?php

namespace App\Http\Controllers;

use App\Models\MessageAttachment;
use Filament\Facades\Filament;
use Illuminate\Support\Facades\Gate;
use Illuminate\Support\Facades\Storage;
use Symfony\Component\HttpFoundation\StreamedResponse;

/**
 * The only way to a customer's file (PF-M4a R1–R6, specs/021 contracts/media-store.md). It is a page of the panel, so
 * the sign-in level and the organisation were checked before. The file is always downloaded, never shown: it comes
 * from a stranger, and in the panel's own address a page of theirs could act as the person who opens it.
 */
class DownloadAttachment extends Controller
{
    public function __invoke(string $tenant, string $attachment): StreamedResponse
    {
        $file = MessageAttachment::query()
            ->where('tenant_id', Filament::getTenant()->getKey())
            ->findOrFail($attachment);
        Gate::authorize('download', $file);

        $disk = Storage::disk('media');
        $key = $file->storedKey();
        abort_if($key === null || ! $disk->exists($key), 404);

        return $disk->download($key, $file->downloadName(), [
            'Content-Type' => 'application/octet-stream',
            'X-Content-Type-Options' => 'nosniff',
            'Content-Security-Policy' => "sandbox; default-src 'none'",
            'Cache-Control' => 'private, no-store',
        ]);
    }
}

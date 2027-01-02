<?php

namespace App\Http\Controllers;

use App\Models\MessageAttachment;
use App\Support\Audit;
use App\Support\ShownFile;
use Filament\Facades\Filament;
use Illuminate\Http\Request;
use Illuminate\Support\Facades\Gate;
use Symfony\Component\HttpFoundation\BinaryFileResponse;

/**
 * The only way to a customer's file (PF-M4a R1–R6; CM-M3, specs/024 contracts/files.md R, M). It is a page of the panel, so the sign-in level and the
 * organisation were checked before. Opened by its address it is always downloaded: it comes from a stranger, and in the panel's own address a page of
 * theirs could act as the person who opens it.
 */
class DownloadAttachment extends Controller
{
    public function __invoke(Request $request, string $tenant, string $attachment): BinaryFileResponse
    {
        $organisation = Filament::getTenant()->getKey();
        $row = MessageAttachment::query()->where('tenant_id', $organisation)->findOrFail($attachment);
        Gate::authorize('download', $row);
        $file = ShownFile::at($organisation, $row->storedKey()) ?? abort(404);
        if ($row->isMarked()) { // M4: before its first byte. If this fails, nothing is given out.
            Audit::record('document.opened', $organisation, $request->user(), 'user', 'attachment', $row->getKey(), []);
        }

        return $file->response($request, $row->file_name, "attachment-{$row->getKey()}", $row->isMarked());
    }
}

<?php

namespace App\Http\Controllers;

use App\Models\OutboundMessage;
use App\Support\Permission;
use App\Support\ShownFile;
use Filament\Facades\Filament;
use Illuminate\Http\Request;
use Illuminate\Support\Facades\Gate;
use Symfony\Component\HttpFoundation\BinaryFileResponse;

/** The file of a reply, once `ai-media` has put it into the media store (CM-M3 FR-1633; specs/024 contracts/files.md R). Only a customer's file can be marked. */
class DownloadSentFile extends Controller
{
    public function __invoke(Request $request, string $tenant, string $reply): BinaryFileResponse
    {
        $organisation = Filament::getTenant()->getKey();
        $row = OutboundMessage::query()->where('tenant_id', $organisation)->whereNotNull('media_storage_key')->findOrFail($reply);
        Gate::authorize(Permission::InboxView->value);
        $file = ShownFile::at($organisation, $row->media_storage_key) ?? abort(404);

        return $file->response($request, $row->media_file_name, "reply-{$row->getKey()}");
    }
}

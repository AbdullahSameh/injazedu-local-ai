<?php

namespace App\Http\Controllers;

use Illuminate\Http\RedirectResponse;
use Illuminate\Http\Request;

final class RedirectOldAddress extends Controller
{
    // Fixed segments take precedence over Filament's tenant slug, including with cached routes.
    public const SCREENS = [
        'alert-rules', 'alerts', 'classification-accuracy', 'incidents', 'live-attention-queue',
        'model-profiles', 'moderators', 'possible-violations', 'telegram-chats', 'users',
    ];

    public function __invoke(Request $request): RedirectResponse
    {
        // Keep the encoded path and filters. Authentication happens at the destination,
        // so Laravel remembers the new URL when someone follows an old alert while signed out.
        $target = $request->is('admin/*')
            ? '/admin/injazedu/'.substr($request->path(), strlen('admin/'))
            : '/admin';
        $query = $request->server('QUERY_STRING', '');

        return redirect($target.($query === '' ? '' : '?'.$query), 302);
    }
}

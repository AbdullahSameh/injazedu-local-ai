<?php

use App\Http\Middleware\GuardUploads;
use App\Http\Middleware\SetPanelLocale;

/*
 * Only what differs from Livewire's own file, which fills in the rest.
 */
return [
    // CM-M2 (FR-1537, specs/023 contracts/channels-panel.md A6): the file of a reply. Meta takes 100 MB, and `ReplyFile` knows the
    // limit of each kind. Livewire replaces this list as a whole, so it stands here complete.
    'temporary_file_upload' => [
        'disk' => 'uploads', // `ai-media` tidies it every day.
        'rules' => ['required', 'file', 'max:102400'],
        'directory' => null,
        'middleware' => [SetPanelLocale::class, GuardUploads::class, 'throttle:20,1'], // The address is not the panel's, and a refusal is read there.
        'preview_mimes' => [],
        'max_upload_time' => 15, // Minutes: 100 MB at 1 Mbit/s.
        'cleanup' => true,
    ],
];

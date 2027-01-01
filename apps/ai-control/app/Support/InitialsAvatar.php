<?php

namespace App\Support;

use Filament\AvatarProviders\Contracts\AvatarProvider;
use Filament\Facades\Filament;
use Illuminate\Database\Eloquent\Model;

/**
 * The round picture with the initials of a person or an organisation (CM-M3 F196, SC-1611). Filament's own provider has it drawn by ui-avatars.com,
 * so every page of the panel told another server the initials, and the address of whoever opened it. This one is drawn here, and looks the same.
 */
final class InitialsAvatar implements AvatarProvider
{
    public function get(Model $record): string
    {
        $words = preg_split('/[^\p{L}\p{N}]*(?:\s+|$)[^\p{L}\p{N}]*|^[^\p{L}\p{N}]+/u', Filament::getNameForDefaultAvatar($record), flags: PREG_SPLIT_NO_EMPTY);
        $initials = e(mb_strtoupper(implode('', array_map(fn (string $word): string => mb_substr($word, 0, 1), array_slice($words, 0, 2)))));

        return 'data:image/svg+xml;base64,'.base64_encode(
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><rect width="64" height="64" fill="#09090b"/>'
            .'<text x="50%" y="50%" dy=".1em" fill="#fff" font-family="Inter, sans-serif" font-size="28" text-anchor="middle" dominant-baseline="middle">'
            .$initials.'</text></svg>');
    }
}

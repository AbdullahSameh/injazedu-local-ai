<?php

namespace App\Filament\Inbox\Resources\Members\Pages;

use App\Filament\Inbox\Resources\Members\MemberActions;
use App\Filament\Inbox\Resources\Members\MemberResource;
use Filament\Resources\Pages\ListRecords;

class ListMembers extends ListRecords
{
    protected static string $resource = MemberResource::class;

    protected function getHeaderActions(): array
    {
        return [MemberActions::addMember()];
    }
}

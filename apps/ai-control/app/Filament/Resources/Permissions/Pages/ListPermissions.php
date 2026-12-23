<?php

namespace App\Filament\Resources\Permissions\Pages;

use App\Filament\Resources\Permissions\PermissionResource;
use Filament\Resources\Pages\ListRecords;

/** No header action: P7. */
class ListPermissions extends ListRecords
{
    protected static string $resource = PermissionResource::class;
}

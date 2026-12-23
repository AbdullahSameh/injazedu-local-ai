<?php

namespace App\Filament\Resources\Roles\Pages;

use App\Filament\Resources\Roles\RoleResource;
use App\Filament\Resources\Roles\Schemas\RoleForm;
use App\Models\TenantRole;
use App\Services\RoleRefused;
use App\Services\RoleService;
use Filament\Facades\Filament;
use Filament\Resources\Pages\CreateRecord;
use Illuminate\Database\Eloquent\Model;
use Illuminate\Validation\ValidationException;

class CreateRole extends CreateRecord
{
    protected static string $resource = RoleResource::class;

    /** The service, not a plain insert: it enforces every rule and writes the event. */
    protected function handleRecordCreation(array $data): Model
    {
        try {
            $event = app(RoleService::class)->create(
                Filament::getTenant(), Filament::auth()->user(), (string) $data['name'],
                RoleForm::flatten((array) ($data['permissions'] ?? [])),
            );
        } catch (RoleRefused $e) {
            throw ValidationException::withMessages(['data.'.($e->field ?? 'name') => $e->getMessage()]);
        }

        return TenantRole::findOrFail($event->subject_id);
    }
}

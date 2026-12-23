<?php

namespace App\Filament\Resources\Roles\Pages;

use App\Filament\Resources\Roles\RoleActions;
use App\Filament\Resources\Roles\RoleResource;
use App\Filament\Resources\Roles\Schemas\RoleForm;
use App\Models\TenantRole;
use App\Services\RoleRefused;
use App\Services\RoleService;
use Filament\Facades\Filament;
use Filament\Resources\Pages\EditRecord;
use Illuminate\Contracts\Support\Htmlable;
use Illuminate\Database\Eloquent\Model;
use Illuminate\Validation\ValidationException;

/**
 * A role this person may not change opens read-only, with the reason, and has no Save. RoleService refuses a forged save.
 */
class EditRole extends EditRecord
{
    protected static string $resource = RoleResource::class;

    public function getSubheading(): string|Htmlable|null
    {
        return RoleResource::blocker($this->getRecord());
    }

    protected function getHeaderActions(): array
    {
        return [RoleActions::reset(), RoleActions::archive()];
    }

    protected function getFormActions(): array
    {
        return RoleResource::blocker($this->getRecord()) === null ? parent::getFormActions() : [];
    }

    protected function mutateFormDataBeforeFill(array $data): array
    {
        /** @var TenantRole $role */
        $role = $this->getRecord();
        $data['permissions'] = RoleForm::stateFor($role);

        return $data;
    }

    protected function handleRecordUpdate(Model $record, array $data): Model
    {
        try {
            app(RoleService::class)->change(
                Filament::getTenant(), Filament::auth()->user(), $record,
                (string) ($data['name'] ?? $record->name), RoleForm::flatten((array) ($data['permissions'] ?? [])),
            );
        } catch (RoleRefused $e) {
            throw ValidationException::withMessages(['data.'.($e->field ?? 'name') => $e->getMessage()]);
        }

        return $record->refresh();
    }
}

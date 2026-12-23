<?php

namespace App\Filament\Resources\Organisations\Pages;

use App\Filament\Resources\Organisations\OrganisationActions;
use App\Filament\Resources\Organisations\OrganisationResource;
use App\Services\OrganisationRefused;
use App\Services\OrganisationService;
use Filament\Facades\Filament;
use Filament\Resources\Pages\EditRecord;
use Illuminate\Database\Eloquent\Model;
use Illuminate\Validation\ValidationException;

/** No delete: an organisation's id is on its roles, members and history. Suspend it instead. */
class EditOrganisation extends EditRecord
{
    protected static string $resource = OrganisationResource::class;

    protected function getHeaderActions(): array
    {
        return [OrganisationActions::suspend(), OrganisationActions::reactivate()];
    }

    protected function handleRecordUpdate(Model $record, array $data): Model
    {
        try {
            app(OrganisationService::class)->update(Filament::auth()->user(), $record, [
                'name' => (string) $data['name'],
                'default_locale' => (string) $data['default_locale'],
                'timezone' => (string) $data['timezone'],
            ]);
        } catch (OrganisationRefused $e) {
            throw ValidationException::withMessages(['data.'.($e->field ?? 'name') => $e->getMessage()]);
        }

        return $record->refresh();
    }
}

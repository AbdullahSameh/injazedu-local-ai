<?php

namespace App\Filament\Resources\Organisations\Pages;

use App\Filament\Resources\Organisations\OrganisationResource;
use App\Services\OrganisationRefused;
use App\Services\OrganisationService;
use Filament\Facades\Filament;
use Filament\Resources\Pages\CreateRecord;
use Illuminate\Database\Eloquent\Model;
use Illuminate\Validation\ValidationException;

class CreateOrganisation extends CreateRecord
{
    protected static string $resource = OrganisationResource::class;

    /** The service, not a plain insert: it writes the event, and it turns the database's refusals into form errors. */
    protected function handleRecordCreation(array $data): Model
    {
        try {
            return app(OrganisationService::class)->create(
                Filament::auth()->user(), (string) $data['slug'], (string) $data['name'], (string) $data['default_locale'],
                (string) $data['timezone'], (bool) ($data['is_synthetic'] ?? false),
            );
        } catch (OrganisationRefused $e) {
            throw ValidationException::withMessages(['data.'.($e->field ?? 'name') => $e->getMessage()]);
        }
    }
}

<?php

namespace App\Filament\Resources\Users\Pages;

use App\Filament\Resources\Users\UserActions;
use App\Filament\Resources\Users\UserResource;
use App\Models\User;
use App\Services\AccountAudit;
use App\Services\SuperAdminService;
use App\Support\Audit;
use DomainException;
use Filament\Facades\Filament;
use Filament\Resources\Pages\EditRecord;
use Illuminate\Database\Eloquent\Model;
use Illuminate\Support\Facades\DB;
use Illuminate\Validation\ValidationException;

/**
 * No `DeleteAction`: an account's id is stamped on history. Access is withdrawn by ending its memberships, and the
 * super admin mark by the switch, under P2.
 */
class EditUser extends EditRecord
{
    protected static string $resource = UserResource::class;

    protected function getHeaderActions(): array
    {
        return [UserActions::resetAuthenticator(), UserActions::unlock()];
    }

    /** Everything or nothing: a refused mark leaves the name and password as they were. */
    protected function handleRecordUpdate(Model $record, array $data): Model
    {
        return DB::transaction(function () use ($record, $data): Model {
            /** @var User $record */
            $actor = Filament::auth()->user();
            $wanted = (bool) ($this->data['is_super_admin'] ?? $record->isSuperAdmin());
            if ($wanted !== $record->isSuperAdmin()) {
                try {
                    $service = app(SuperAdminService::class);
                    $wanted ? $service->give($record, $actor) : $service->withdraw($record, $actor);
                } catch (DomainException $e) {
                    throw ValidationException::withMessages(['data.is_super_admin' => $e->getMessage()]);
                }
            }
            $changedPassword = filled($data['password'] ?? null);
            $before = $record->only(['name', 'email']);
            $record = parent::handleRecordUpdate($record, $data);
            app(AccountAudit::class)->updated($record, $actor, $before);
            if ($changedPassword) {
                Audit::record('password.changed', null, $actor, 'user', 'user', $record->getKey(), []);
            }

            return $record;
        });
    }
}

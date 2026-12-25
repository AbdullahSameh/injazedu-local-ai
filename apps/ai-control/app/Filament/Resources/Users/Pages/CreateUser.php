<?php

namespace App\Filament\Resources\Users\Pages;

use App\Filament\Resources\Users\UserResource;
use App\Models\User;
use App\Services\AccountAudit;
use App\Services\SuperAdminService;
use DomainException;
use Filament\Facades\Filament;
use Filament\Resources\Pages\CreateRecord;
use Illuminate\Database\Eloquent\Model;
use Illuminate\Support\Facades\DB;
use Illuminate\Validation\ValidationException;

class CreateUser extends CreateRecord
{
    protected static string $resource = UserResource::class;

    /** A new account has no mark and no organisation (B5). The switch, if set, goes through the service. */
    protected function handleRecordCreation(array $data): Model
    {
        return DB::transaction(function () use ($data): Model {
            /** @var User $user */
            $user = parent::handleRecordCreation($data);
            app(AccountAudit::class)->created($user, Filament::auth()->user());
            if ($this->data['is_super_admin'] ?? false) {
                try {
                    app(SuperAdminService::class)->give($user, Filament::auth()->user());
                } catch (DomainException $e) {
                    throw ValidationException::withMessages(['data.is_super_admin' => $e->getMessage()]);
                }
            }

            return $user;
        });
    }
}

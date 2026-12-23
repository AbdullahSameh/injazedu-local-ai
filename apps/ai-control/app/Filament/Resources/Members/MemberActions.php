<?php

namespace App\Filament\Resources\Members;

use App\Models\TenantMembership;
use App\Models\TenantRole;
use App\Models\TenantRoleCapability;
use App\Models\User;
use App\Services\MembershipService;
use Closure;
use DomainException;
use Filament\Actions\Action;
use Filament\Facades\Filament;
use Filament\Forms\Components\Select;
use Filament\Forms\Components\TextInput;
use Filament\Notifications\Notification;
use Illuminate\Validation\Rules\Password;
use SensitiveParameter;

final class MemberActions
{
    public static function addMember(): Action
    {
        return Action::make('addMember')
            ->label(__('Add member'))
            ->authorize(fn (): bool => MemberResource::canCreate())
            ->schema([
                TextInput::make('email')->label(__('Email'))->required()->email()->maxLength(255)
                    ->helperText(__('For an existing account, enter only the email and role.')),
                TextInput::make('name')->label(__('Name'))->maxLength(255)->extraInputAttributes(['dir' => 'auto']),
                TextInput::make('password')->label(__('Password'))->password()->autocomplete('new-password')
                    ->rule(Password::default())->same('passwordConfirmation'),
                TextInput::make('passwordConfirmation')->label(__('Confirm password'))->password()
                    ->autocomplete('new-password')->dehydrated(false),
                self::role(),
            ])
            ->action(fn (MembershipService $service, #[SensitiveParameter] array $data) => self::run(
                fn () => $service->addMember(Filament::getTenant(), Filament::auth()->user(),
                    $data['email'], $data['role'], $data['name'] ?? null, $data['password'] ?? null),
            ));
    }

    public static function changeRole(): Action
    {
        return Action::make('changeRole')
            ->label(__('Change role'))
            ->authorize('changeRole')
            ->schema([self::role()])
            ->action(fn (MembershipService $service, TenantMembership $record, array $data) => self::run(
                fn () => $service->changeRole(Filament::getTenant(), Filament::auth()->user(), $record, $data['role']),
            ));
    }

    public static function endMembership(): Action
    {
        return Action::make('endMembership')
            ->label(__('End membership'))
            ->authorize('endMembership')
            ->requiresConfirmation()
            ->action(fn (MembershipService $service, TenantMembership $record) => self::run(
                fn () => $service->end(Filament::getTenant(), Filament::auth()->user(), $record),
            ));
    }

    public static function makeOwner(): Action
    {
        return Action::make('makeOwner')
            ->label(__('Make owner'))
            ->authorize('makeOwner')
            ->requiresConfirmation()
            ->modalDescription(fn (TenantMembership $record): string => $record->tenant?->memberships()
                ->where('status', 'active')->where('user_id', Filament::auth()->id())
                ->whereHas('tenantRole', fn ($role) => $role->where('template', 'owner'))->exists()
                ? __('This member will become the owner and you will become an admin.')
                : __('This member will become the owner and the current owner will become an admin.'))
            ->action(fn (MembershipService $service, TenantMembership $record) => self::run(
                fn () => $service->transferOwnership(Filament::getTenant(), Filament::auth()->user(), $record),
            ));
    }

    /** A super admin names the first owner of an organisation that has none (FR-930). */
    public static function nameOwner(): Action
    {
        return Action::make('nameOwner')
            ->label(__('Name the first owner'))
            ->authorize('platform')
            ->visible(fn (): bool => ! TenantMembership::where('status', 'active')
                ->whereHas('tenantRole', fn ($role) => $role->where('template', 'owner'))->exists())
            ->schema([
                TextInput::make('email')->label(__('Email'))->required()->email()->maxLength(255)
                    ->helperText(__('An existing account. Create the account first on the Users screen.')),
            ])
            ->action(function (MembershipService $service, array $data): void {
                $user = User::where('email', trim($data['email']))->first();
                if (! $user) {
                    Notification::make()->danger()->title(__('Unknown account.'))->send();

                    return;
                }
                self::run(fn () => $service->nameOwner(Filament::getTenant(), $user, false, Filament::auth()->user()));
            });
    }

    /**
     * The organisation's active roles that the person may give (B2): everything in the role is held by them. The Owner
     * is named or transferred, never chosen here. The service refuses anything else, whatever this list showed.
     */
    private static function role(): Select
    {
        return Select::make('role')->label(__('Role'))->required()
            ->options(function (): array {
                $tenant = Filament::getTenant();
                $held = Filament::auth()->user()->capabilitiesNow($tenant);
                $keys = TenantRoleCapability::where('tenant_id', $tenant->getKey())->get()
                    ->groupBy('role_id')->map(fn ($rows) => $rows->pluck('capability_key')->all());

                return TenantRole::where('tenant_id', $tenant->getKey())->whereNull('archived_at')
                    ->where(fn ($query) => $query->whereNull('template')->orWhere('template', '!=', 'owner'))
                    ->orderByRaw('template is null')->orderBy('name')->get()
                    ->filter(fn (TenantRole $role): bool => ! array_diff($keys[$role->id] ?? [], $held))
                    ->mapWithKeys(fn (TenantRole $role): array => [$role->id => $role->label()])->all();
            });
    }

    private static function run(Closure $change): void
    {
        try {
            $change();
        } catch (DomainException $e) {
            Notification::make()->danger()->title($e->getMessage())->send();
        }
    }
}

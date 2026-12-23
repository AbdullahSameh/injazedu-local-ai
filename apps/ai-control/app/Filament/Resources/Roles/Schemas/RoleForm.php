<?php

namespace App\Filament\Resources\Roles\Schemas;

use App\Filament\Resources\Roles\RoleResource;
use App\Models\Capability;
use App\Models\TenantRole;
use App\Services\RoleService;
use App\Support\Permission;
use Filament\Facades\Filament;
use Filament\Forms\Components\CheckboxList;
use Filament\Forms\Components\TextInput;
use Filament\Schemas\Components\Section;
use Filament\Schemas\Components\Utilities\Get;
use Filament\Schemas\Components\Utilities\Set;
use Filament\Schemas\Schema;
use Illuminate\Support\Collection;
use Illuminate\Support\Str;

/**
 * FR-924…FR-926. The permissions are grouped, each group can select all and be searched, and a permission the person
 * may not give is shown locked. Ticking an action also ticks the permission that shows its screen (R9): the server does
 * not require it, because an action without its screen has nothing to act on. A starting role keeps its name.
 * The state is `permissions.{group}`, and the pages flatten it before calling RoleService.
 */
class RoleForm
{
    public static function configure(Schema $schema): Schema
    {
        $groups = self::groups();
        $locked = self::locked();

        return $schema->components([
            TextInput::make('name')
                ->label(__('Name'))->required()->maxLength(60)->extraInputAttributes(['dir' => 'auto'])
                ->disabled(fn (?TenantRole $record): bool => $record?->isStarting() || RoleResource::blocker($record) !== null)
                ->dehydrated(fn (?TenantRole $record): bool => ! $record?->isStarting()),
            ...$groups->map(fn (Collection $group, string $label): Section => Section::make(__($label))
                ->collapsible()
                ->schema([
                    CheckboxList::make('permissions.'.Str::slug($label))
                        ->hiddenLabel()
                        ->validationAttribute(__('Permissions'))
                        ->options($group->mapWithKeys(fn (Capability $c): array => [$c->key => __($c->label)])->all())
                        ->descriptions($group->mapWithKeys(fn (Capability $c): array => [$c->key => $c->key])->all())
                        ->disableOptionWhen(fn (string $value): bool => in_array($value, $locked, true))
                        // A locked permission a role already holds stays ticked and must not fail the form: RoleService
                        // refuses a locked one being added or removed (R4, R5), with a message that says why.
                        ->in($group->pluck('key')->all())
                        ->disabled(fn (?TenantRole $record): bool => RoleResource::blocker($record) !== null)
                        ->bulkToggleable()
                        ->searchable()
                        ->live()
                        ->afterStateUpdated(fn (Get $get, Set $set) => self::tickScreens($get, $set)),
                ]))->values()->all(),
        ]);
    }

    /** @return Collection<string, Collection<int, Capability>> permissions by group label, in catalogue order */
    private static function groups(): Collection
    {
        return Capability::orderBy('sort_order')->get()->groupBy('group_label');
    }

    /**
     * The permissions this person may not give, so the form shows them locked (R4, R5): those they do not hold, and the
     * management ones unless they are the owner or a super admin. A person with no organisation has none to give.
     *
     * @return list<string>
     */
    private static function locked(): array
    {
        $user = Filament::auth()->user();
        $tenant = Filament::getTenant();
        $all = Permission::keys();
        if (! $user || ! $tenant) {
            return $all;
        }
        $roles = app(RoleService::class);
        $locked = array_diff($all, $user->capabilitiesNow($tenant));
        if (! $roles->handsOutManagement($tenant, $user)) {
            $locked = [...$locked, ...$roles->managementKeys()];
        }

        return array_values(array_unique($locked));
    }

    /** R9: every ticked action brings the permission to see its screen, whichever group that is in. */
    private static function tickScreens(Get $get, Set $set): void
    {
        $ticked = [];
        foreach ((array) $get('permissions') as $keys) {
            $ticked = [...$ticked, ...(array) $keys];
        }
        foreach ($ticked as $key) {
            $screen = Permission::tryFrom($key)?->screenPermission()->value;
            if ($screen && ! in_array($screen, $ticked, true)) {
                $ticked[] = $screen;
            }
        }
        foreach (self::groups() as $label => $group) {
            $set('permissions.'.Str::slug($label), array_values(array_intersect($group->pluck('key')->all(), $ticked)));
        }
    }

    /**
     * The form's `permissions` state as one list of keys.
     *
     * @return list<string>
     */
    public static function flatten(array $state): array
    {
        $keys = [];
        foreach ($state as $group) {
            $keys = [...$keys, ...array_map('strval', (array) $group)];
        }

        return array_values(array_unique($keys));
    }

    /**
     * What the form shows for a role: its keys in their groups. The Owner holds every permission.
     *
     * @return array<string, list<string>>
     */
    public static function stateFor(TenantRole $role): array
    {
        $held = $role->template === 'owner'
            ? Permission::keys()
            : $role->capabilities()->pluck('capability_key')->all();
        $state = [];
        foreach (self::groups() as $label => $group) {
            $state[Str::slug($label)] = array_values(array_intersect($group->pluck('key')->all(), $held));
        }

        return $state;
    }
}

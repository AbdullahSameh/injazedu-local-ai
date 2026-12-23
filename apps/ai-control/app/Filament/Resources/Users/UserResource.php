<?php

namespace App\Filament\Resources\Users;

use App\Filament\Resources\Users\Pages\CreateUser;
use App\Filament\Resources\Users\Pages\EditUser;
use App\Filament\Resources\Users\Pages\ListUsers;
use App\Filament\Resources\Users\Schemas\UserForm;
use App\Filament\Resources\Users\Tables\UsersTable;
use App\Models\User;
use BackedEnum;
use Filament\Resources\Resource;
use Filament\Schemas\Schema;
use Filament\Support\Icons\Heroicon;
use Filament\Tables\Table;
use Illuminate\Database\Eloquent\Builder;
use Illuminate\Support\Facades\DB;
use UnitEnum;

/**
 * Accounts (PF-M3.1 T942, FR-916, P6): a Platform screen, so only the super admin mark opens it. It lists the
 * organisations each account belongs to, its super admin mark, its sign-in lock and its authenticator. The
 * "Panel access" switch is gone: entry comes from a membership or the mark (X1). No delete: a user id is stamped on
 * history (`closed_by_user_id`, `opened_by_user_id`, `created_by_user_id`), so an account stays.
 */
class UserResource extends Resource
{
    protected static ?int $navigationSort = 100;

    protected static bool $isScopedToTenant = false;

    protected static ?string $model = User::class;

    protected static string|BackedEnum|null $navigationIcon = Heroicon::OutlinedUsers;

    public static function getNavigationGroup(): string|UnitEnum|null
    {
        return __('Platform');
    }

    public static function getModelLabel(): string
    {
        return __('user');
    }

    public static function getPluralModelLabel(): string
    {
        return __('users');
    }

    /** The organisations an account may open, and how many, read across organisations with plain queries (L2). */
    public static function getEloquentQuery(): Builder
    {
        $memberships = fn () => DB::table('tenant_memberships as m')
            ->join('tenants as t', 't.id', 'm.tenant_id')
            ->whereColumn('m.user_id', 'users.id')->where('m.status', 'active')->where('t.status', 'active');

        return parent::getEloquentQuery()->select('users.*')
            ->selectSub($memberships()->selectRaw('count(*)'), 'organisation_count')
            ->selectSub($memberships()->selectRaw("string_agg(t.name, ', ' order by t.id)"), 'organisation_names');
    }

    public static function form(Schema $schema): Schema
    {
        return UserForm::configure($schema);
    }

    public static function table(Table $table): Table
    {
        return UsersTable::configure($table);
    }

    public static function getPages(): array
    {
        return [
            'index' => ListUsers::route('/'),
            'create' => CreateUser::route('/create'),
            'edit' => EditUser::route('/{record}/edit'),
        ];
    }
}

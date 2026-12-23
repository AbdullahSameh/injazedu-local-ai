<?php

namespace App\Filament\Resources\Members;

use App\Filament\Resources\Members\Pages\ListMembers;
use App\Filament\Resources\Members\Tables\MembersTable;
use App\Models\TenantMembership;
use BackedEnum;
use Filament\Resources\Resource;
use Filament\Support\Icons\Heroicon;
use Filament\Tables\Table;

class MemberResource extends Resource
{
    protected static ?int $navigationSort = 90;

    protected static ?string $model = TenantMembership::class;

    protected static ?string $tenantRelationshipName = 'memberships';

    protected static ?string $tenantOwnershipRelationshipName = 'tenant';

    protected static string|BackedEnum|null $navigationIcon = Heroicon::OutlinedUsers;

    public static function getNavigationGroup(): string
    {
        return __('Organisation');
    }

    public static function getModelLabel(): string
    {
        return __('member');
    }

    public static function getPluralModelLabel(): string
    {
        return __('Members');
    }

    public static function table(Table $table): Table
    {
        return MembersTable::configure($table);
    }

    public static function getPages(): array
    {
        return ['index' => ListMembers::route('/')];
    }
}

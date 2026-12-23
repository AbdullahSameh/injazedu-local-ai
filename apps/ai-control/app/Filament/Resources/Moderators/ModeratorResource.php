<?php

namespace App\Filament\Resources\Moderators;

use App\Filament\Resources\Moderators\Pages\CreateModerator;
use App\Filament\Resources\Moderators\Pages\EditModerator;
use App\Filament\Resources\Moderators\Pages\ListModerators;
use App\Filament\Resources\Moderators\RelationManagers\AssignmentsRelationManager;
use App\Filament\Resources\Moderators\Schemas\ModeratorForm;
use App\Filament\Resources\Moderators\Tables\ModeratorsTable;
use App\Models\Moderator;
use BackedEnum;
use Filament\Resources\Resource;
use Filament\Schemas\Schema;
use Filament\Support\Icons\Heroicon;
use Filament\Tables\Table;
use UnitEnum;
use Illuminate\Database\Eloquent\Model;

/**
 * Moderators are declared, never read live from the platform's administrator list (FR-031).
 * Ownership history lives on `AssignmentsRelationManager`, not a resource of its own
 * (`control-panel-moderation.md` §3, D-TG-66).
 */
class ModeratorResource extends Resource
{
    protected static ?int $navigationSort = 60;

    protected static bool $isScopedToTenant = false;

    protected static ?string $model = Moderator::class;

    protected static string|BackedEnum|null $navigationIcon = Heroicon::OutlinedUserGroup;

    public static function getNavigationGroup(): string|UnitEnum|null
    {
        return __('Telegram groups');
    }

    // PF-M3.1 T933 (D-PF-72, X7): the edit page opens for everyone who may see the record. Saving is
    // refused without the manage permission, by the page and by the policy.
    public static function canEdit(Model $record): bool
    {
        return static::canView($record);
    }

    public static function getModelLabel(): string
    {
        return __('moderator');
    }

    public static function getPluralModelLabel(): string
    {
        return __('moderators');
    }

    public static function form(Schema $schema): Schema
    {
        return ModeratorForm::configure($schema);
    }

    public static function table(Table $table): Table
    {
        return ModeratorsTable::configure($table);
    }

    public static function getRelations(): array
    {
        return [
            AssignmentsRelationManager::class,
        ];
    }

    public static function getPages(): array
    {
        return [
            'index' => ListModerators::route('/'),
            'create' => CreateModerator::route('/create'),
            'edit' => EditModerator::route('/{record}/edit'),
        ];
    }
}

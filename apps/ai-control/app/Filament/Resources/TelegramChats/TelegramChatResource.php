<?php

namespace App\Filament\Resources\TelegramChats;

use App\Filament\Resources\TelegramChats\Pages\EditTelegramChat;
use App\Filament\Resources\TelegramChats\Pages\ListTelegramChats;
use App\Filament\Resources\TelegramChats\RelationManagers\TeamRelationManager;
use App\Filament\Resources\TelegramChats\Schemas\TelegramChatForm;
use App\Filament\Resources\TelegramChats\Tables\TelegramChatsTable;
use App\Models\TelegramChat;
use BackedEnum;
use Filament\Resources\Resource;
use Filament\Schemas\Schema;
use Filament\Support\Icons\Heroicon;
use Filament\Tables\Table;
use UnitEnum;
use Illuminate\Database\Eloquent\Model;

/**
 * List and edit only (`control-panel-moderation.md` §2). Groups are discovered by TG-M1's
 * capture, never typed in, and deleting one would orphan messages and assignments — so there is
 * no create page and no delete action anywhere on this resource (FR-046). TG-M2.1 S4: the edit
 * page carries the group's Team.
 */
class TelegramChatResource extends Resource
{
    protected static ?int $navigationSort = 50;

    protected static bool $isScopedToTenant = false;

    protected static ?string $model = TelegramChat::class;

    protected static string|BackedEnum|null $navigationIcon = Heroicon::OutlinedChatBubbleLeftRight;

    public static function getNavigationGroup(): string|UnitEnum|null
    {
        return __('Telegram groups');
    }

    public static function getNavigationLabel(): string
    {
        return __('Groups');
    }

    // PF-M3.1 T933 (D-PF-72, X7): the edit page opens for everyone who may see the record. Saving is
    // refused without the manage permission, by the page and by the policy.
    public static function canEdit(Model $record): bool
    {
        return static::canView($record);
    }

    public static function getModelLabel(): string
    {
        return __('telegram chat');
    }

    public static function getPluralModelLabel(): string
    {
        return __('telegram chats');
    }

    public static function form(Schema $schema): Schema
    {
        return TelegramChatForm::configure($schema);
    }

    public static function table(Table $table): Table
    {
        return TelegramChatsTable::configure($table);
    }

    public static function getRelations(): array
    {
        return [
            TeamRelationManager::class,
        ];
    }

    public static function getPages(): array
    {
        return [
            'index' => ListTelegramChats::route('/'),
            'edit' => EditTelegramChat::route('/{record}/edit'),
        ];
    }
}

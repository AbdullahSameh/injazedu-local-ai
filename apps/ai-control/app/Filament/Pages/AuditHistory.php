<?php

namespace App\Filament\Pages;

use App\Filament\Support\AuditTable;
use App\Support\Permission;
use BackedEnum;
use Filament\Facades\Filament;
use Filament\Pages\Page;
use Filament\Schemas\Components\EmbeddedTable;
use Filament\Schemas\Schema;
use Filament\Support\Icons\Heroicon;
use Filament\Tables\Concerns\InteractsWithTable;
use Filament\Tables\Contracts\HasTable;
use Filament\Tables\Table;
use UnitEnum;

/**
 * Organisation › Audit history (PF-M3.2 T1025, FR-1002, contracts/audit-history.md G2): the events of the open organisation
 * and no others, for a holder of `audit.view` there. It writes nothing and offers no action (G5).
 */
class AuditHistory extends Page implements HasTable
{
    use InteractsWithTable;

    protected static ?int $navigationSort = 93;

    protected static ?string $slug = 'audit-history';

    protected static string|BackedEnum|null $navigationIcon = Heroicon::OutlinedClock;

    public static function canAccess(): bool
    {
        return (bool) Filament::auth()->user()?->can(Permission::AuditView->value);
    }

    public static function getNavigationGroup(): string|UnitEnum|null
    {
        return __('Organisation');
    }

    public static function getNavigationLabel(): string
    {
        return __('Audit history');
    }

    public function getTitle(): string
    {
        return __('Audit history');
    }

    public function content(Schema $schema): Schema
    {
        return $schema->components([EmbeddedTable::make()]);
    }

    public function table(Table $table): Table
    {
        return AuditTable::organisation($table, Filament::getTenant());
    }
}

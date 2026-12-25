<?php

namespace App\Filament\Pages;

use App\Filament\Support\AuditTable;
use BackedEnum;
use Filament\Pages\Page;
use Filament\Schemas\Components\EmbeddedTable;
use Filament\Schemas\Schema;
use Filament\Support\Icons\Heroicon;
use Filament\Tables\Concerns\InteractsWithTable;
use Filament\Tables\Contracts\HasTable;
use Filament\Tables\Table;
use Illuminate\Support\Facades\Gate;
use UnitEnum;

/**
 * Platform › Audit history (PF-M3.2 T1023, FR-1001, contracts/audit-history.md G1): every event of every organisation, and
 * those of none. A Platform screen, so only the super admin mark opens it. It writes nothing and offers no action (G5).
 */
class SystemAuditHistory extends Page implements HasTable
{
    use InteractsWithTable;

    protected static ?int $navigationSort = 109;

    protected static ?string $slug = 'system-audit-history';

    protected static string|BackedEnum|null $navigationIcon = Heroicon::OutlinedClock;

    public static function canAccess(): bool
    {
        return Gate::allows('platform');
    }

    public static function getNavigationGroup(): string|UnitEnum|null
    {
        return __('Platform');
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
        return AuditTable::platform($table);
    }
}

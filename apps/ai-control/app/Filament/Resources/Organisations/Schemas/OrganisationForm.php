<?php

namespace App\Filament\Resources\Organisations\Schemas;

use DateTimeZone;
use Filament\Forms\Components\Select;
use Filament\Forms\Components\TextInput;
use Filament\Forms\Components\Toggle;
use Filament\Schemas\Schema;

/**
 * FR-913. The address (slug) is chosen once and never changes. The test switch is on the create form only, and a real
 * organisation is refused by the database until row-level security exists (FR-915), whatever this form sends.
 */
class OrganisationForm
{
    public static function configure(Schema $schema): Schema
    {
        $zones = array_combine(DateTimeZone::listIdentifiers(), DateTimeZone::listIdentifiers());

        return $schema->components([
            TextInput::make('name')
                ->label(__('Name'))->required()->maxLength(120)->extraInputAttributes(['dir' => 'auto']),
            TextInput::make('slug')
                ->label(__('Address'))
                ->helperText(__('Used in the web address, for example /admin/the-address. It cannot be changed later.'))
                ->required(fn (string $operation): bool => $operation === 'create')
                ->disabled(fn (string $operation): bool => $operation !== 'create')
                ->dehydrated(fn (string $operation): bool => $operation === 'create')
                ->minLength(3)->maxLength(40)
                ->regex('/^[a-z0-9]+(-[a-z0-9]+)*$/')
                ->validationMessages(['regex' => __('The address uses 3 to 40 lowercase letters, digits and single hyphens.')]),
            Select::make('default_locale')
                ->label(__('Language'))->required()->default('ar')
                ->options(['ar' => 'العربية', 'en' => 'English']),
            Select::make('timezone')
                ->label(__('Time zone'))->required()->default('Asia/Riyadh')
                ->searchable()->options($zones),
            Toggle::make('is_synthetic')
                ->label(__('Test organisation'))
                ->default(true)
                ->visible(fn (string $operation): bool => $operation === 'create')
                ->helperText(__('A real organisation needs row-level security (PF-M5). Until then only a test organisation can be created.')),
        ]);
    }
}

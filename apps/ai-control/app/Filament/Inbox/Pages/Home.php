<?php

namespace App\Filament\Inbox\Pages;

use Filament\Pages\Dashboard;

class Home extends Dashboard
{
    public static function getNavigationLabel(): string
    {
        return __('Home');
    }

    public function getTitle(): string
    {
        return static::getNavigationLabel();
    }

    public function getWidgets(): array
    {
        return [];
    }
}

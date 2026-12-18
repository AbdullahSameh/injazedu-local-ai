<?php

use App\Providers\AppServiceProvider;
use App\Providers\Filament\AdminPanelProvider;
use App\Providers\Filament\InboxPanelProvider;

return [
    AppServiceProvider::class,
    AdminPanelProvider::class,
    InboxPanelProvider::class,
];

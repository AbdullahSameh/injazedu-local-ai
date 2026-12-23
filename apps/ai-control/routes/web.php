<?php

use App\Http\Controllers\RedirectOldAddress;
use App\Http\Middleware\AssertNoTenantDatabaseContext;
use Illuminate\Support\Facades\Route;

Route::get('/', function () {
    return view('welcome');
});

Route::match(['GET', 'HEAD', 'POST'], '/inbox/{rest?}', RedirectOldAddress::class)
    ->where('rest', '.*')
    ->middleware(AssertNoTenantDatabaseContext::class);

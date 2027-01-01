<?php

use App\Http\Middleware\SetTenantDatabaseContext;
use App\Support\DatabaseError;
use Illuminate\Foundation\Application;
use Illuminate\Foundation\Configuration\Exceptions;
use Illuminate\Foundation\Configuration\Middleware;

return Application::configure(basePath: dirname(__DIR__))
    ->withRouting(
        web: __DIR__.'/../routes/web.php',
        commands: __DIR__.'/../routes/console.php',
        health: '/up',
    )
    ->withMiddleware(function (Middleware $middleware): void {
        // Wrap the Livewire update endpoint so the tenant survives the middleware replay.
        $middleware->web(append: [SetTenantDatabaseContext::class.':cleanup']);
    })
    ->withExceptions(function (Exceptions $exceptions): void {
        $exceptions->report(DatabaseError::report(...));
    })->create();

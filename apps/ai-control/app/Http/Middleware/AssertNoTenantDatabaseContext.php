<?php

namespace App\Http\Middleware;

use Closure;
use Illuminate\Http\Request;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Log;
use Symfony\Component\HttpFoundation\Response;

class AssertNoTenantDatabaseContext
{
    public const SETTING = 'app.tenant_id';

    public function handle(Request $request, Closure $next): Response
    {
        self::assertEmpty();

        return $next($request);
    }

    public static function assertEmpty(): void
    {
        $value = DB::scalar('SELECT current_setting(?, true)', [self::SETTING]);

        if ($value !== null && $value !== '') {
            Log::error('Inherited tenant database context', ['tenant_id' => (int) $value]);
            abort(500);
        }
    }
}

<?php

namespace Tests\Feature;

use Illuminate\Foundation\Testing\DatabaseTransactions;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Route;
use Tests\TestCase;

class ReservedNamesTest extends TestCase
{
    use DatabaseTransactions;

    public function test_all_fixed_first_segments_are_reserved_by_the_database(): void
    {
        $check = DB::scalar(<<<'SQL'
            SELECT pg_get_constraintdef(oid)
            FROM pg_constraint
            WHERE conrelid = 'tenants'::regclass AND conname = 'ck_tenant_slug_reserved'
            SQL);
        $this->assertNotEmpty($check);
        foreach (Route::getRoutes() as $route) {
            $parts = explode('/', $route->uri());
            if ($parts[0] !== 'admin' || ! isset($parts[1]) || $parts[1] === '{tenant}') {
                continue;
            }

            $this->assertStringContainsString("'{$parts[1]}'", $check, $route->uri());
        }
    }
}

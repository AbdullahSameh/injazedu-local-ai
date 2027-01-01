<?php

namespace App\Http\Controllers;

use App\Models\Tenant;
use App\Models\User;
use App\Support\InboxPulse;
use App\Support\Permission;
use Filament\Facades\Filament;
use Illuminate\Http\JsonResponse;
use Illuminate\Http\Request;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Gate;

/**
 * What an open inbox asks every 4 seconds (CM-M3 FR-1607, FR-1610; specs/024 contracts/news-and-load.md Q, working-together.md R). It is an address
 * of the panel, so the sign-in level and the organisation were checked before. It draws nothing, and its answer has no word of anybody in it.
 */
class InboxNews extends Controller
{
    public function __invoke(Request $request): JsonResponse
    {
        Gate::authorize(Permission::InboxView->value);
        /** @var Tenant $tenant */
        $tenant = Filament::getTenant();
        /** @var User $person */
        $person = $request->user();
        $conversation = self::id($request->json('conversation'));
        $message = self::id($request->json('message'));
        if ($conversation !== null && $message !== null) {
            // R1. The page names the message only if its tab is visible. One of another conversation or organisation changes nothing.
            DB::select('SELECT mark_conversation_read(?, ?, ?, ?)', [$tenant->getKey(), $conversation, $person->getKey(), $message]);
        }
        $pulse = InboxPulse::of($tenant, $person, $conversation);

        return response()->json(['list' => $pulse->list, 'conversation' => $pulse->conversation, 'new' => $pulse->new])
            ->header('Cache-Control', 'no-store');
    }

    private static function id(mixed $given): ?int
    {
        return is_int($given) && $given > 0 ? $given : null;
    }
}

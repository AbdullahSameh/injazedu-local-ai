<?php

namespace App\Http\Middleware;

use App\Models\User;
use App\Support\Permission;
use App\Support\UploadRoom;
use Closure;
use Illuminate\Http\Request;
use Illuminate\Support\Facades\DB;
use Symfony\Component\HttpFoundation\Response;

/**
 * Livewire's one address for files (CM-M2, specs/023 contracts/sending.md U1). Every Livewire page can hand out a signature for it, the
 * sign-in page too, and the signature names nobody. So who sends 100 MB is asked here: somebody who may reply in an organisation (CM-M3,
 * specs/024 contracts/files.md U1) or manages its channels. The act itself then asks again, for the open organisation.
 */
class GuardUploads
{
    public function __construct(private readonly UploadRoom $room) {}

    public function handle(Request $request, Closure $next): Response
    {
        $user = $request->user();
        abort_unless($user instanceof User && DB::table('tenant_member_capabilities')
            ->where('user_id', $user->getKey())->whereIn('capability_key', [Permission::InboxReply->value, Permission::ChannelsManage->value])->exists(), 403);
        if (! $this->room->isLeft()) {
            // Livewire says this beside the field.
            return response()->json(['errors' => ['files.0' => [UploadRoom::refusal()]]], 422);
        }

        return $next($request);
    }
}

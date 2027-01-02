<?php

namespace App\Policies;

use App\Models\MessageAttachment;
use App\Models\User;
use App\Services\InboxRules;
use App\Support\Permission;
use Illuminate\Support\Facades\DB;

/** Who may open a customer's file (PF-M4a R3; CM-M3, specs/024 contracts/files.md R2, M3). It is asked for the open organisation, at every request. */
class MessageAttachmentPolicy
{
    public function download(User $user, MessageAttachment $attachment): bool
    {
        return $user->can(Permission::InboxView->value)
            && (! $attachment->isMarked() || InboxRules::mayOpenMarked($user, $this->holder($attachment)));
    }

    private function holder(MessageAttachment $attachment): ?int
    {
        $conversation = DB::table('messages')->where('tenant_id', $attachment->tenant_id)->where('id', $attachment->message_id)->select('conversation_id');

        return DB::table('conversation_holder')->where('tenant_id', $attachment->tenant_id)->whereIn('conversation_id', $conversation)->value('holder_user_id');
    }
}

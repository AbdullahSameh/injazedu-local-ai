<?php

namespace App\Policies;

use App\Models\MessageAttachment;
use App\Models\User;

/**
 * Who may download a customer's file (PF-M4a R3, specs/021 contracts/media-store.md). Nobody, a super admin included,
 * until CM-M3 brings the inbox: it replaces `false` here by its inbox's permission, and changes nothing else.
 */
class MessageAttachmentPolicy
{
    public function download(User $user, MessageAttachment $attachment): bool
    {
        return false;
    }
}

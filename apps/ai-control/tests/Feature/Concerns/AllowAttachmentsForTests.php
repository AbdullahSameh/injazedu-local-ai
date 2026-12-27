<?php

namespace Tests\Feature\Concerns;

use App\Models\MessageAttachment;
use App\Models\User;

/** What CM-M3 will put into `MessageAttachmentPolicy`, with a permission that exists today. */
class AllowAttachmentsForTests
{
    public function download(User $user, MessageAttachment $attachment): bool
    {
        return $user->can('test_probe.use');
    }
}

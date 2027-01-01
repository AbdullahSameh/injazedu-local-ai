<?php

namespace App\Support;

use App\Models\Tenant;
use App\Models\User;

/** The words of the inbox that more than one place says (CM-M3; specs/024 contracts/inbox-page.md W, working-together.md S3). */
final class InboxWords
{
    public const NOT_SAVED = 'not_saved';

    /** What a refusal says, by the code that the database's functions and `InboxRules` give it. */
    public const REFUSALS = [
        self::NOT_SAVED => 'It could not be saved. Nothing was changed.',
        'not_allowed' => 'You cannot do this here.',
        'not_a_member' => 'You cannot do this here.',
        'message_not_here' => 'You cannot do this here.',
        'document_not_found' => 'You cannot do this here.',
        'conversation_not_found' => 'This conversation is not here.',
        'already_assigned' => ':name has this conversation.',
        'another_conversation_open' => 'The customer has a newer open conversation. Your text is there now.',
        'newer_message' => 'A new message has arrived. Read it before you resolve.',
        'label_not_found' => 'This label is archived.',
        'not_after_the_stop' => 'Choose a message that the customer wrote after the stop.',
    ];

    /** @param array<string, string> $names */
    public static function refusal(string $why, array $names = []): string
    {
        return __(self::REFUSALS[$why], $names);
    }

    /** A colleague's name. Somebody who was never a member is "Platform", as in the organisation's history (018 W2). */
    public static function person(Tenant $tenant, int $id): string
    {
        $name = User::query()->whereKey($id)->whereIn('id', AuditNames::membersOf($tenant))->value('name');

        return $name === null ? __('Platform') : AuditNames::isolated($name);
    }
}

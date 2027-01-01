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

    /** W3: what a message is, if its text does not say it. */
    public const KINDS = [
        'image' => 'Picture', 'audio' => 'Voice message or audio', 'video' => 'Video', 'document' => 'Document', 'sticker' => 'Sticker',
        'location' => 'Place', 'contacts' => 'Contact card', 'button' => 'Pressed: :text', 'template' => 'Template :name',
        'unsupported' => 'This kind of message cannot be shown.',
        'edit' => 'The customer edited a message. WhatsApp does not send us the new text.',
    ];

    /** The signs of a reply in the list. Its whole sentence stands in the conversation. */
    public const SIGNS = ['refused' => 'Refused', 'unknown' => 'Not confirmed', 'queued' => 'Waiting to be sent'];

    /** @param array<string, string> $names */
    public static function refusal(string $why, array $names = []): string
    {
        return __(self::REFUSALS[$why], $names);
    }

    /** A colleague's name. Somebody who was never a member is "Platform", as in the organisation's history (018 W2). */
    public static function person(Tenant $tenant, int $id): string
    {
        return self::people($tenant, [$id])[$id];
    }

    /**
     * The same for many, in one question.
     *
     * @param  array<int|null>  $ids
     * @return array<int, string> a name for each of them
     */
    public static function people(Tenant $tenant, array $ids): array
    {
        $ids = array_values(array_unique(array_filter($ids)));
        $names = $ids === [] ? [] : User::query()->whereKey($ids)->whereIn('id', AuditNames::membersOf($tenant))->pluck('name', 'id')->all();

        return array_map(fn (int $id): string => isset($names[$id]) ? AuditNames::isolated($names[$id]) : __('Platform'), array_combine($ids, $ids));
    }

    /**
     * A message in few words: its text, or what it is. A place and a contact card are named and not read out: their text is an address or a number.
     *
     * @param  string|null  $what  the name of a template, the type of a file of ours, or Meta's word for a kind that we do not know
     */
    public static function message(string $kind, ?string $text, ?string $what): string
    {
        if ($kind === 'media') {
            $kind = match (strstr($what ?? '', '/', true)) {
                'image' => 'image', 'audio' => 'audio', 'video' => 'video', default => 'document',
            };
        }
        if ($kind === 'unsupported' && $what === 'edit') {
            $kind = 'edit';
        }

        return match (true) {
            $kind === 'button' => __(self::KINDS[$kind], ['text' => $text ?? '']),
            $kind === 'template' => __(self::KINDS[$kind], ['name' => $what ?? '']),
            ($text ?? '') !== '' && ! in_array($kind, ['location', 'contacts'], true) => $text,
            default => isset(self::KINDS[$kind]) ? __(self::KINDS[$kind]) : '',
        };
    }
}

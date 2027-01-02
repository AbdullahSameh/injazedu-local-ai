<?php

namespace App\Support;

use App\Models\Tenant;
use App\Models\User;
use Illuminate\Support\Carbon;

/** The words of the inbox that more than one place says (CM-M3; specs/024 contracts/inbox-page.md W, working-together.md S3). */
final class InboxWords
{
    public const NOT_SAVED = 'not_saved';

    /**
     * What a refusal says, by the code that the database's functions and the inbox's services give it. Two codes only say it in other words (T1732). A rule
     * of the sender that is not here has its own sentence (`ReplyResult::RULES`).
     */
    public const REFUSALS = [
        self::NOT_SAVED => 'It could not be saved. Nothing was changed.',
        'not_allowed' => 'You cannot do this here.',
        'not_a_member' => 'You cannot do this here.',
        'message_not_here' => 'You cannot do this here.',
        'document_not_found' => 'You cannot do this here.',
        'conversation_not_found' => 'This conversation is not here.',
        'already_assigned' => ':name has this conversation.',
        'was_faster' => ':name was faster and has this conversation now. Your text is still here.',
        'another_conversation_open' => 'The customer has a newer open conversation. Your text is there now.',
        'newer_conversation' => 'The customer has a newer open conversation.',
        'newer_message' => 'A new message has arrived. Read it before you resolve.',
        'too_long' => 'The message has more than 4,096 characters.',
        'caption_too_long' => 'A text beside a file may have up to 1,024 characters.',
        'sent_before' => 'An earlier version of this text is already on its way. Press Send again to send this one too.',
        'cannot_have_it' => 'This person cannot reply here any more. Choose somebody else.',
        'too_late' => 'Too late: this reply is already being sent.',
        'suspended' => 'Your organisation is suspended. Nothing can be sent.',
        'WINDOW' => 'The customer wrote more than 24 hours ago. WhatsApp allows only approved templates now.',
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

    /** W4: what a customer's file was marked as. */
    public const MARKS = ['identity_document' => 'Identity document', 'payment_receipt' => 'Payment receipt'];

    /** V5: why there is no file, by what the worker stored. */
    public const NO_FILE = [
        'pending' => 'The file is on its way.', 'rejected' => 'The file was not stored: it is not what WhatsApp announced.',
        'failed' => self::FILE_GONE, 'expired' => self::FILE_GONE, 'purged' => self::FILE_GONE,
    ];

    public const FILE_GONE = 'The file is no longer available.';

    /** W2: what happened. Somebody gives a conversation, takes it, or sets it free: in the database that is one kind. */
    public const EVENTS = [
        'opened' => 'Opened', 'reopened' => 'Opened again', 'taken' => ':name took the conversation', 'given' => ':name gave the conversation to :other',
        'freed' => ':name set the conversation free', 'status_changed' => ':name set it to: :state', 'label_applied' => ':name added the label :label',
        'label_removed' => ':name removed the label :label', 'reply_cancelled' => ':name cancelled a reply', 'document_marked' => ':name marked a document',
        'mark_cleared' => ':name removed a mark',
    ];

    /** W2: what a customer stopped or allowed, by the action and the purpose. `service` stands for everything, because nothing stops it alone. */
    public const CONSENTS = [
        'opt_out.service' => 'Everything stopped', 'opt_out.marketing' => 'Offers stopped', 'opt_in.service' => 'Messages allowed again',
        'opt_in.marketing' => 'Agreed to offers', 'cleared.service' => 'Stop taken back: it was a mistake', 'cleared.marketing' => 'Stop taken back: it was a mistake',
    ];

    /** W2: by what. */
    public const SOURCES = [
        'keyword' => ':date, written by the customer', 'template_button' => ':date, with a button', 'channel_setting' => ":date, in WhatsApp's settings",
        'agent' => ':date, recorded by :name',
    ];

    /** The signs of a reply in the list. Its whole sentence stands in the conversation. */
    public const SIGNS = ['refused' => 'Refused', 'unknown' => 'Not confirmed', 'queued' => 'Waiting to be sent'];

    /** @param array<string, string> $names */
    public static function refusal(string $why, array $names = []): string
    {
        return __(self::REFUSALS[$why] ?? ReplyResult::RULES[$why], $names);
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
        $isText = ! in_array($kind, ['location', 'contacts', 'button', 'template'], true);

        return match (true) {
            $isText && ($text ?? '') !== '' => $text,
            $kind === 'text' => self::gone(),
            default => self::kind($kind, $text, $what) ?? '',
        };
    }

    /** What a message is, in a word or a sentence. Null for a text, which says it itself. */
    public static function kind(string $kind, ?string $text, ?string $what): ?string
    {
        if ($kind === 'media') {
            $kind = match (strstr($what ?? '', '/', true)) {
                'image' => 'image', 'audio' => 'audio', 'video' => 'video', default => 'document',
            };
        }
        if ($kind === 'unsupported' && $what === 'edit') {
            $kind = 'edit';
        }

        return match ($kind) {
            'text' => null,
            'button' => __(self::KINDS[$kind], ['text' => AuditNames::isolated($text ?? '')]),
            'template' => __(self::KINDS[$kind], ['name' => AuditNames::isolated($what ?? '')]),
            default => isset(self::KINDS[$kind]) ? __(self::KINDS[$kind]) : null,
        };
    }

    /** A text that was removed when its time was over. */
    public static function gone(): string
    {
        return __('This text is no longer kept.');
    }

    /** W2: when and by what a customer stopped or allowed something. */
    public static function how(Tenant $tenant, string $source, Carbon $at, ?string $name): string
    {
        $date = self::moment($tenant, $at);

        return isset(self::SOURCES[$source]) ? __(self::SOURCES[$source], ['date' => $date, 'name' => $name ?? __('Platform')]) : $date;
    }

    /** Date and time in the organisation's own time. */
    public static function moment(Tenant $tenant, Carbon $at): string
    {
        return self::day($tenant, $at).' '.$at->copy()->timezone($tenant->timezone)->format('H:i');
    }

    public static function day(Tenant $tenant, Carbon $at): string
    {
        return $at->copy()->timezone($tenant->timezone)->locale(app()->getLocale())->isoFormat('D MMMM YYYY');
    }
}

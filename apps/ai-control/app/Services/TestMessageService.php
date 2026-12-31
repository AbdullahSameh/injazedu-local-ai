<?php

namespace App\Services;

use App\Models\ChannelNumber;
use App\Models\MessageTemplate;
use App\Models\OutboundMessage;
use App\Models\Tenant;
use App\Models\User;
use App\Support\Audit;
use App\Support\AuditNames;
use App\Support\ReplyFile;
use App\Support\ReplyResult;
use App\Support\TemplateValues;
use Illuminate\Database\Query\Builder;
use Illuminate\Support\Carbon;
use Illuminate\Support\Collection;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Str;
use Livewire\Features\SupportFileUploads\TemporaryUploadedFile;

/**
 * A test message from the panel (CM-M2 FR-1543; specs/023 contracts/channels-panel.md A5–A8). It is an ordinary reply of the person who
 * sends it: it goes the way of every other one, and the rules are asked before it leaves. The panel sends nothing itself.
 */
final class TestMessageService
{
    public const TEXT = 'text';

    public const FILE = 'file';

    public const TEMPLATE = 'template';

    /** A5. */
    private const MOST_PEOPLE = 50;

    public function __construct(private readonly ReplyFiles $files) {}

    /**
     * A7: why nothing can leave from this number now, or null. `$ready` is its row of `channel_readiness`.
     */
    public static function whyNot(ChannelNumber $number, ?object $ready): ?string
    {
        return match (true) {
            $ready === null || $number->status !== 'active' || ! $number->sending_enabled
                || ! $ready->account_in_use || ! $ready->account_confirmed || ! $ready->number_confirmed => ReplyResult::rule('ACCOUNT'),
            $ready->account_blocked || $ready->number_blocked => ReplyResult::rule('META_BLOCKED'),
            default => null,
        };
    }

    /**
     * To whom: with a template anybody who is known at this number, and otherwise those who wrote in the last 24 hours. Their name
     * and when they wrote, and nothing that they wrote.
     *
     * @return array<int, string> by our own number of the contact, the latest first
     */
    public function people(ChannelNumber $number, bool $withTemplate, string $search = ''): array
    {
        $search = trim($search);

        return $this->threads($number)
            ->when(! $withTemplate, fn ($query) => $query->where('is_open', true))
            ->when($search !== '', fn ($query) => $query->where(fn ($query) => $query
                ->whereRaw('display_name ILIKE ?', ['%'.addcslashes($search, '%_\\').'%'])
                ->orWhereRaw("coalesce(btrim(display_name), '') = '' AND contact_id::text = ?", [preg_replace('/\D+/', '', $search)])))
            ->orderByRaw('last_inbound_at DESC NULLS LAST, contact_id')->limit(self::MOST_PEOPLE)->get()
            ->mapWithKeys(fn (object $person): array => [$person->contact_id => self::personTitle($person)])->all();
    }

    public function personName(ChannelNumber $number, int $contactId): ?string
    {
        $person = $this->threads($number)->where('contact_id', $contactId)->first();

        return $person === null ? null : self::personTitle($person);
    }

    /** @return Collection<int, MessageTemplate> by id: those that the rules would let leave */
    public function templates(ChannelNumber $number): Collection
    {
        return MessageTemplate::query()->where('tenant_id', $number->tenant_id)->where('whatsapp_account_id', $number->whatsapp_account_id)
            ->whereNull('replaced_at')->orderBy('name')->orderBy('language')->get()
            ->filter(fn (MessageTemplate $template): bool => $template->canBeSent())->keyBy('id');
    }

    /**
     * A text beside a file is its caption.
     *
     * @param  string  $request  made when the form was opened, so pressing twice sends once
     * @param  array{kind: string, contact: int, text?: ?string, file?: ?TemporaryUploadedFile, template?: ?int, values?: array<string, mixed>}  $message
     */
    public function send(User $actor, Tenant $tenant, int $numberId, string $request, array $message): OutboundMessage
    {
        ChannelRules::requireManager($actor, $tenant);
        $sent = Str::isUuid($request) ? $this->sentBefore($actor, $tenant, $numberId, $request) : null;
        if ($sent !== null) {
            return $sent;
        }
        $number = ChannelNumber::query()->where('tenant_id', $tenant->getKey())->find($numberId)
            ?? throw new ChannelRefused(__('You cannot manage channels here.'));
        $this->requireWay($tenant, $number, $message); // Before a file is kept for a message that cannot leave.
        // A file can be large, so it is read before anything is locked.
        $content = $this->contentOf($tenant, $number, $message);

        return ChannelRules::act(function () use ($actor, $tenant, $numberId, $request, $message, $content): OutboundMessage {
            $number = ChannelRules::number($actor, $tenant, $numberId);
            $sent = $this->sentBefore($actor, $tenant, $numberId, $request);
            if ($sent !== null) {
                return $sent;
            }
            $conversation = $this->openConversation($actor, $number, $this->requireWay($tenant, $number, $message));
            $id = DB::scalar(
                "SELECT enqueue_outbound(?, ?, ?::uuid, 'agent', ?, ?, ?, ?, ?, ?::jsonb, ?, ?, NULL, ?, ?)",
                [$tenant->getKey(), $conversation, $request, $actor->getKey(), $content['purpose'] ?? 'service', $content['kind'], $content['body'] ?? null,
                    $content['template'] ?? null, $content['params'] ?? null, $content['file']['key'] ?? null, $content['file']['type'] ?? null,
                    $content['file']['name'] ?? null, $content['file']['size'] ?? null],
            );
            Audit::record('test_message.sent', $tenant->getKey(), $actor, 'user', 'channel_number', $numberId, ['message_kind' => $message['kind']]);

            return OutboundMessage::query()->where('tenant_id', $tenant->getKey())->findOrFail($id);
        });
    }

    private function sentBefore(User $actor, Tenant $tenant, int $numberId, string $request): ?OutboundMessage
    {
        return OutboundMessage::query()->where('tenant_id', $tenant->getKey())->where('channel_account_id', $numberId)
            ->where('author_user_id', $actor->getKey())->where('client_request_id', $request)->first();
    }

    /** @return array<string, mixed> what `enqueue_outbound` takes */
    private function contentOf(Tenant $tenant, ChannelNumber $number, array $message): array
    {
        $text = trim((string) ($message['text'] ?? ''));
        $file = $message['file'] ?? null;

        return match ($message['kind']) {
            self::TEXT => ['kind' => 'text', 'body' => $text],
            self::FILE => ['kind' => 'media', 'body' => $text === '' ? null : $text, 'file' => $this->keep($tenant, $file)],
            self::TEMPLATE => $this->templateOf($tenant, $number, (int) ($message['template'] ?? 0), $message['values'] ?? [], $file),
        };
    }

    /** A8: the template may have changed since the form was opened. */
    private function templateOf(Tenant $tenant, ChannelNumber $number, int $id, array $typed, ?TemporaryUploadedFile $file): array
    {
        $template = $this->templates($number)->get($id) ?? throw new ChannelRefused(ReplyResult::rule('TEMPLATE_VALID'), 'template');
        $values = $template->values();
        $kept = $values->file === null ? null : $this->keep($tenant, $file);
        if ($kept !== null && ReplyFile::shownAs($kept['type']) !== $values->file) {
            throw new ChannelRefused(__('WhatsApp does not take this kind of file.'), 'file');
        }
        $params = $values->params($typed);
        if (! $values->fit($params, $values->file)) {
            throw new ChannelRefused(__('This template needs a value for every field.'), 'template');
        }

        return ['kind' => 'template', 'template' => $id, 'params' => TemplateValues::json($params), 'purpose' => $template->purpose(), 'file' => $kept];
    }

    /** @return array{key: string, type: string, name: string, size: int} */
    private function keep(Tenant $tenant, ?TemporaryUploadedFile $file): array
    {
        return $this->files->keep($tenant, $file ?? throw new ChannelRefused(__('The file is not here any more. Choose it again.'), 'file'));
    }

    /** The number can send, and to this person. @return object the person, with their thread */
    private function requireWay(Tenant $tenant, ChannelNumber $number, array $message): object
    {
        $why = self::whyNot($number, DB::table('channel_readiness')->where('tenant_id', $tenant->getKey())->where('channel_account_id', $number->getKey())->first());
        if ($why !== null) {
            throw new ChannelRefused($why);
        }
        $person = $this->threads($number)->where('contact_id', $message['contact'])->first()
            ?? throw new ChannelRefused(__('Choose who gets the message.'), 'to');
        if (! $person->is_open && $message['kind'] !== self::TEMPLATE) {
            throw new ChannelRefused(ReplyResult::rule('WINDOW'), 'to');
        }

        return $person;
    }

    /** The person's conversation at this number. A resolved one is opened again in the name of who writes. */
    private function openConversation(User $actor, ChannelNumber $number, object $person): int
    {
        $conversation = DB::table('conversations')->where('tenant_id', $number->tenant_id)->where('thread_id', $person->thread_id)
            ->orderByRaw("status = 'resolved'")->orderByDesc('id')->first(['id', 'status']);
        if ($conversation->status === 'resolved') {
            DB::select("SELECT set_conversation_status(?, ?, 'open', ?)", [$number->tenant_id, $conversation->id, $actor->getKey()]);
        }

        return $conversation->id;
    }

    /** Each contact of the number once, with the thread in which they wrote last. */
    private function threads(ChannelNumber $number): Builder
    {
        $threads = DB::table('channel_threads AS t')
            ->join('channel_thread_window AS w', fn ($join) => $join->on('w.tenant_id', 't.tenant_id')->on('w.thread_id', 't.id'))
            ->join('contact_identities AS i', fn ($join) => $join->on('i.tenant_id', 't.tenant_id')->on('i.id', 't.contact_identity_id'))
            ->join('contacts AS c', fn ($join) => $join->on('c.tenant_id', 'i.tenant_id')->on('c.id', 'i.contact_id'))
            ->where('t.tenant_id', $number->tenant_id)->where('t.channel_account_id', $number->getKey())
            ->whereNull('c.deleted_at')->whereNull('c.erased_at')->whereNull('c.merged_into_id')
            ->whereExists(fn ($query) => $query->from('conversations AS v')->whereColumn('v.tenant_id', 't.tenant_id')->whereColumn('v.thread_id', 't.id'))
            ->selectRaw('DISTINCT ON (c.id) c.id AS contact_id, c.display_name, t.id AS thread_id, t.last_inbound_at, w.is_open')
            ->orderByRaw('c.id, t.last_inbound_at DESC NULLS LAST, t.id DESC');

        return DB::query()->fromSub($threads, 'people');
    }

    private static function personTitle(object $person): string
    {
        $name = trim((string) $person->display_name);
        $name = $name === '' ? __('Customer :number', ['number' => $person->contact_id]) : AuditNames::isolated($name);

        return $person->last_inbound_at === null ? $name
            : __(':name — wrote :ago', ['name' => $name, 'ago' => Carbon::parse($person->last_inbound_at)->diffForHumans()]);
    }
}

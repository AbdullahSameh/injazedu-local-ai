<?php

namespace App\Services;

use App\Models\ChannelNumber;
use App\Models\MessageTemplate;
use App\Models\OutboundMessage;
use App\Models\Tenant;
use App\Models\User;
use App\Support\ReplyFile;
use App\Support\ReplyResult;
use App\Support\TemplateValues;
use Illuminate\Support\Collection;
use Illuminate\Support\Facades\DB;
use Livewire\Features\SupportFileUploads\TemporaryUploadedFile;

/**
 * What a reply is made of, and the only way from the panel into the queue (CM-M3 D-CM-107; specs/024 contracts/working-together.md T6, N2).
 * The inbox and the test message both use it. It does not ask who may reply: whoever calls it has done that, and holds the lock. Nothing
 * is sent here. The worker takes the reply, and asks the rules before it leaves.
 *
 * @phpstan-type Content array{kind: string, purpose?: string, body?: ?string, template?: int, params?: string, file?: ?array{key: string, type: string, name: string, size: int}}
 */
final class ReplyService
{
    public const TEXT = 'text';

    public const FILE = 'file';

    public const TEMPLATE = 'template';

    /** WhatsApp's own limit, and the database's. */
    public const MOST_CHARACTERS = 4096;

    /** WhatsApp's limit for a text beside a file. */
    public const MOST_BESIDE_A_FILE = 1024;

    public function __construct(private readonly ReplyFiles $files) {}

    /** @return Collection<int, MessageTemplate> by id: those that the rules would let leave from this number (023 A8) */
    public function templates(ChannelNumber $number): Collection
    {
        return MessageTemplate::query()->where('tenant_id', $number->tenant_id)->where('whatsapp_account_id', $number->whatsapp_account_id)
            ->whereNull('replaced_at')->orderBy('name')->orderBy('language')->get()
            ->filter(fn (MessageTemplate $template): bool => $template->canBeSent())->keyBy('id');
    }

    /**
     * What was typed and chosen, as the database takes it. A file can be large, so this runs before anything is locked. A text beside a file
     * is its caption.
     *
     * @param  array{kind: string, text?: ?string, file?: ?TemporaryUploadedFile, template?: ?int, values?: array<string, mixed>}  $message
     * @return Content
     */
    public function contentOf(Tenant $tenant, ChannelNumber $number, array $message): array
    {
        $text = trim((string) ($message['text'] ?? ''));
        $file = $message['file'] ?? null;

        return match ($message['kind']) {
            self::TEXT => ['kind' => 'text', 'body' => $text],
            self::FILE => ['kind' => 'media', 'body' => $text === '' ? null : $text, 'file' => $this->keep($tenant, $file)],
            self::TEMPLATE => $this->templateOf($tenant, $number, (int) ($message['template'] ?? 0), $message['values'] ?? [], $file),
        };
    }

    /**
     * T2: a reply of this person, who takes the conversation with it if it was nobody's. The same request gives the same reply again.
     *
     * @param  bool  $forOthers  they may act in a colleague's conversation, which does not become theirs (T3)
     * @param  Content  $content
     * @param  int|null  $answers  the message that it answers
     */
    public function reply(User $actor, Tenant $tenant, int $conversationId, bool $forOthers, string $request, array $content, ?int $answers = null): OutboundMessage
    {
        return $this->stored($tenant, DB::scalar(
            'SELECT reply_to_conversation(?, ?, ?, ?, ?::uuid, ?, ?, ?, ?, ?::jsonb, ?, ?, ?, ?, ?)',
            [$tenant->getKey(), $conversationId, $actor->getKey(), $forOthers, $request, ...self::columns($content, $answers)],
        ));
    }

    /**
     * 023 A6: a test message of this person. It takes no conversation.
     *
     * @param  Content  $content
     */
    public function testMessage(User $actor, Tenant $tenant, int $conversationId, string $request, array $content): OutboundMessage
    {
        return $this->stored($tenant, DB::scalar(
            "SELECT enqueue_outbound(?, ?, ?::uuid, 'agent', ?, ?, ?, ?, ?, ?::jsonb, ?, ?, ?, ?, ?)",
            [$tenant->getKey(), $conversationId, $request, $actor->getKey(), ...self::columns($content)],
        ));
    }

    /** @return list<mixed> from the purpose to the size of the file: both functions take them in this order */
    private static function columns(array $content, ?int $answers = null): array
    {
        $file = $content['file'] ?? null;

        return [
            $content['purpose'] ?? 'service', $content['kind'], $content['body'] ?? null, $content['template'] ?? null, $content['params'] ?? null,
            $file['key'] ?? null, $file['type'] ?? null, $answers, $file['name'] ?? null, $file['size'] ?? null,
        ];
    }

    private function stored(Tenant $tenant, int $id): OutboundMessage
    {
        return OutboundMessage::query()->where('tenant_id', $tenant->getKey())->findOrFail($id);
    }

    /** 023 A8: the template may have changed since the form was opened. */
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
        return $this->files->keep($tenant, $file ?? throw ReplyFiles::gone());
    }
}

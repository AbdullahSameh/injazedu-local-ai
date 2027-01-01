<?php

namespace Tests\Feature\Concerns;

use App\Models\ChannelNumber;
use App\Models\User;
use Illuminate\Support\Facades\Storage;
use Illuminate\Support\Str;

/**
 * Conversations as an inbox meets them (CM-M3 T1702): with an age, a state, a person, replies in each state, notes, labels, stops and
 * files. The rows are written as the worker or a former act left them, so nothing here proves an act. Nobody in them is real.
 */
trait SeedsInbox
{
    use SeedsMessages;

    /**
     * A new customer's conversation that begins with one message.
     *
     * @return array{contact: int, thread: int, conversation: int, message: int, tenant: int, number: int}
     */
    protected function talk(ChannelNumber $number, int $ago = 60, ?string $name = 'Planted customer', string $status = 'open', ?User $holder = null, string $text = 'Planted words'): array
    {
        $ids = $this->came($number, ago: $ago, name: $name);
        $here = ['tenant_id' => $number->tenant_id, 'conversation_id' => $ids['conversation']];
        $message = $number->getConnection()->table('messages')->where($here)->value('id');
        $this->changeRow('messages', $message, ['text' => $text]);
        $this->changeRow('conversations', $ids['conversation'], [
            'status' => $status, 'assignee_user_id' => $holder?->id, 'resolved_at' => $status === 'resolved' ? $this->ago(0) : null,
        ]);

        return $ids + ['message' => $message, 'tenant' => $number->tenant_id, 'number' => $number->id];
    }

    /**
     * One more message of the customer. `$ago` is Meta's time, and `$received` ours, for a message that came late.
     *
     * @param  array<string, mixed>  $more
     */
    protected function wrote(array $talk, string $text = 'Planted words', int $ago = 30, ?int $received = null, string $kind = 'text', array $more = []): int
    {
        $id = $this->writeRow('messages', $this->in($talk) + [
            'channel_account_id' => $talk['number'], 'direction' => 'in', 'origin' => 'customer', 'kind' => $kind,
            'provider_message_id' => 'wamid.'.Str::random(16), 'text' => $kind === 'text' ? $text : null,
            'provider_ts' => $this->ago($ago), 'received_at' => $this->ago($received ?? $ago),
            'stored_at' => $this->ago($received ?? $ago), ...$more,
        ])['id'];
        $this->changeRow('channel_threads', $talk['thread'], ['last_inbound_at' => $this->ago($ago)]);

        return $id;
    }

    /**
     * A reply in one of the states of `outbound_messages`. An accepted one has its message, as `accept_outbound` writes it. Without a
     * person it is the system's.
     *
     * @param  array<string, mixed>  $more
     */
    protected function replied(array $talk, ?User $by, string $state = 'accepted', string $delivery = 'none', int $ago = 20, string $text = 'Planted reply', array $more = []): int
    {
        $begun = ! in_array($state, ['queued', 'cancelled', 'blocked'], true);
        $reply = $this->writeRow('outbound_messages', $this->in($talk) + [
            'channel_account_id' => $talk['number'], 'client_request_id' => (string) Str::uuid(),
            'origin' => $by === null ? 'system' : 'agent', 'author_user_id' => $by?->id, 'purpose' => 'service', 'kind' => 'text', 'body' => $text,
            'send_state' => $state, 'delivery_state' => $delivery, 'provider_message_id' => $state === 'accepted' ? 'wamid.'.Str::random(16) : null,
            'attempts' => $begun ? 1 : 0, 'created_at' => $this->ago($ago), 'claimed_at' => $begun ? $this->ago($ago) : null,
            'finished_at' => in_array($state, ['queued', 'sending'], true) ? null : $this->ago($ago), ...$more,
        ]);
        if ($state === 'accepted') {
            $this->writeRow('messages', $this->in($talk) + [
                'channel_account_id' => $talk['number'], 'direction' => 'out', 'origin' => $reply['origin'],
                'kind' => $reply['kind'] !== 'media' ? $reply['kind'] : (str_starts_with($reply['media_mime_type'], 'image/') ? 'image' : 'document'),
                'provider_message_id' => $reply['provider_message_id'],
                'provider_ts' => $this->ago($ago), 'received_at' => $this->ago($ago), 'outbound_message_id' => $reply['id'],
            ]);
            $this->changeRow('channel_threads', $talk['thread'], ['last_outbound_at' => $this->ago($ago)]);
        }

        return $reply['id'];
    }

    protected function noted(array $talk, User $by, string $text = 'Planted note', int $ago = 10): int
    {
        return $this->writeRow('conversation_notes', $this->in($talk) + [
            'body' => $text, 'author_user_id' => $by->id, 'created_at' => $this->ago($ago),
        ])['id'];
    }

    /** The label is made when the organisation does not have it yet. */
    protected function labelled(array $talk, User $by, string $name = 'Planted label', string $color = 'green'): int
    {
        $label = $this->writeRow('labels', ['tenant_id' => $talk['tenant'], 'name' => $name, 'color' => $color], 'tenant_id, name')['id'];
        $this->writeRow('conversation_labels', $this->in($talk) + ['label_id' => $label, 'applied_by_user_id' => $by->id]);

        return $label;
    }

    /** What the customer agreed to or stopped: by a word of theirs, or recorded by a person. */
    protected function said(array $talk, string $action = 'opt_out', string $purpose = 'marketing', ?User $recordedBy = null, int $ago = 40, ?int $message = null): int
    {
        return $this->writeRow('contact_consents', [
            'tenant_id' => $talk['tenant'], 'contact_id' => $talk['contact'], 'channel_account_id' => $talk['number'], 'purpose' => $purpose,
            'action' => $action, 'source' => $recordedBy === null ? 'keyword' : 'agent', 'recorded_by_user_id' => $recordedBy?->id,
            'evidence_ref' => 'message:'.($message ?? $talk['message']), 'occurred_at' => $this->ago($ago),
        ])['id'];
    }

    /**
     * A customer's file with its message. A `$content` is put into the store, which the test has faked, under the name of its hash.
     *
     * @param  array<string, mixed>  $more
     * @return array{message: int, attachment: int}
     */
    protected function sentFile(array $talk, string $kind = 'image', string $type = 'image/png', ?string $content = null, string $state = 'stored', ?string $fileName = null, array $more = []): array
    {
        $message = $this->wrote($talk, kind: $kind);
        $hash = hash('sha256', $content ?? "missing {$message}");
        $key = "tenants/{$talk['tenant']}/media/".substr($hash, 0, 2)."/{$hash}";
        if ($content !== null) {
            Storage::disk('media')->put($key, $content);
        }
        $stored = $state === 'stored';

        return ['message' => $message, 'attachment' => $this->writeRow('message_attachments', [
            'tenant_id' => $talk['tenant'], 'message_id' => $message, 'provider_media_id' => '1', 'mime_type' => $type, 'file_name' => $fileName,
            'download_state' => $state, 'sha256' => $stored ? $hash : null, 'storage_key' => $stored ? $key : null,
            'size_bytes' => $stored ? strlen($content ?? 'missing') : null, ...$more,
        ])['id']];
    }

    /** @return array{tenant_id: int, conversation_id: int} */
    private function in(array $talk): array
    {
        return ['tenant_id' => $talk['tenant'], 'conversation_id' => $talk['conversation']];
    }
}

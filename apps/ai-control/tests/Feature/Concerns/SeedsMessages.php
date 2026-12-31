<?php

namespace Tests\Feature\Concerns;

use App\Http\Middleware\AssertNoTenantDatabaseContext;
use App\Models\ChannelNumber;
use App\Models\MessageTemplate;
use App\Models\Tenant;
use Illuminate\Http\UploadedFile;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Str;
use Livewire\Features\SupportFileUploads\FileUploadConfiguration;
use Livewire\Features\SupportFileUploads\TemporaryUploadedFile;

/** Customers' messages and templates, written as the worker would (CM-M2). Nobody in them is real. */
trait SeedsMessages
{
    use WritesForOthers;

    /**
     * One message of a new customer on a number.
     *
     * @return array{contact: int, thread: int, conversation: int}
     */
    protected function came(ChannelNumber $number, string $kind = 'text', int $ago = 60, ?string $file = null, ?string $name = 'Planted customer'): array
    {
        $here = ['tenant_id' => $number->tenant_id];
        $contact = $this->writeRow('contacts', $here + ['display_name' => $name])['id'];
        $thread = $this->writeRow('channel_threads', $here + [
            'channel_account_id' => $number->id, 'last_inbound_at' => $this->ago($ago),
            'contact_identity_id' => $this->writeRow('contact_identities', $here + [
                'contact_id' => $contact, 'channel_account_id' => $number->id, 'kind' => 'wa_bsuid', 'value' => 'planted-'.Str::random(12),
            ])['id'],
        ])['id'];
        $conversation = $this->writeRow('conversations', $here + ['thread_id' => $thread, 'opened_at' => $this->ago($ago)])['id'];
        $message = $this->writeRow('messages', $here + [
            'conversation_id' => $conversation, 'channel_account_id' => $number->id, 'direction' => 'in', 'origin' => 'customer', 'kind' => $kind,
            'provider_message_id' => 'wamid.'.Str::random(16), 'text' => $kind === 'text' ? 'Planted words' : null,
            'provider_ts' => $this->ago($ago), 'received_at' => $this->ago($ago),
        ])['id'];
        if ($file !== null) {
            $this->writeRow('message_attachments', $here + ['message_id' => $message, 'provider_media_id' => '1', 'download_state' => $file]);
        }

        return ['contact' => $contact, 'thread' => $thread, 'conversation' => $conversation];
    }

    protected function messageTemplate(ChannelNumber $number, array $more = []): MessageTemplate
    {
        $row = $this->writeRow('message_templates', [
            'tenant_id' => $number->tenant_id, 'whatsapp_account_id' => $number->whatsapp_account_id, 'meta_template_id' => (string) random_int(10 ** 9, 10 ** 10),
            'name' => 'course_start', 'language' => 'ar', 'category' => 'utility', 'status' => 'APPROVED', 'value_form' => 'positional',
            'components' => [['type' => 'BODY', 'text' => 'Dear {{1}}, your course {{2}} starts.']], 'content_hash' => hash('sha256', Str::random()), ...$more,
        ]);

        return MessageTemplate::query()->findOrFail($row['id']);
    }

    /** The middleware sets it for every request of the panel; a test without a request sets it itself. */
    protected function inOrganisation(Tenant $tenant): void
    {
        DB::select('SELECT set_config(?, ?, true)', [AssertNoTenantDatabaseContext::SETTING, (string) $tenant->id]);
    }

    /** A file as Livewire keeps it between the choice and the button. */
    protected function chosenFile(string $name, string $content): TemporaryUploadedFile
    {
        FileUploadConfiguration::storage();
        $path = FileUploadConfiguration::storeTemporaryFile(UploadedFile::fake()->createWithContent($name, $content), FileUploadConfiguration::disk());

        return TemporaryUploadedFile::createFromLivewire(basename($path));
    }
}

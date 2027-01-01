<?php

namespace Tests\Feature;

use App\Models\ChannelNumber;
use App\Models\OutboundMessage;
use App\Models\Tenant;
use App\Models\User;
use App\Services\InboxRefused;
use App\Services\InboxRules;
use App\Services\LockedConversation;
use App\Services\ReplyService;
use App\Support\Permission;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Storage;
use Illuminate\Support\Str;
use Tests\Feature\Concerns\SeedsChannels;
use Tests\Feature\Concerns\SeedsInbox;
use Tests\Support\SignsIn;
use Tests\TestCase;

/**
 * CM-M3 T1718 (D-CM-107; specs/024 contracts/working-together.md T2, T3, T6): a text, a file and a template become one reply, stored by
 * `reply_to_conversation`. `TestMessageServiceTest` holds the other caller to what it did before.
 */
class ReplyServiceTest extends TestCase
{
    use DatabaseTransactions;
    use SeedsChannels;
    use SeedsInbox;
    use SignsIn;

    private const PDF = '%PDF-1.7 planted';

    private Tenant $tenant;

    private User $manager;

    private User $agent;

    private ChannelNumber $number;

    protected function setUp(): void
    {
        parent::setUp();
        Storage::fake('uploads');
        $this->tenant = $this->tenant('leakage-two');
        $this->manager = $this->managerOf($this->tenant);
        $this->agent = User::factory()->create(['name' => 'Omar']);
        $this->addMember($this->tenant, $this->agent);
        $this->number = $this->number($this->manager, $this->tenant, $this->connectedAccount($this->manager, $this->tenant, $this->app_($this->tenant, $this->manager)));
        $this->inOrganisation($this->tenant);
    }

    /** As the inbox will do it: the content first, and then the act. */
    private function reply(User $actor, array $talk, array $message, ?string $request = null, ?int $answers = null): OutboundMessage
    {
        $replies = app(ReplyService::class);
        $content = $replies->contentOf($this->tenant, $this->number, $message);

        return InboxRules::actInAnyones($actor, $this->tenant, $talk['conversation'], Permission::InboxReply, fn (LockedConversation $here): OutboundMessage => $replies->reply(
            $actor, $this->tenant, $here->id, $here->may(Permission::InboxAssign), $request ?? (string) Str::uuid(), $content, $answers,
        ));
    }

    public function test_a_text_that_answers_a_message_takes_the_conversation(): void
    {
        $talk = $this->talk($this->number);
        $reply = $this->reply($this->agent, $talk, ['kind' => ReplyService::TEXT, 'text' => "  Planted reply\n"], answers: $talk['message']);
        $this->assertSame(
            ['agent', $this->agent->id, 'service', 'text', 'Planted reply', 'queued', $talk['conversation'], $this->number->id, $talk['message']],
            [$reply->origin, $reply->author_user_id, $reply->purpose, $reply->kind, $reply->body, $reply->send_state, $reply->conversation_id, $reply->channel_account_id, $reply->reply_to_message_id],
        );
        $this->assertSame($this->agent->id, DB::table('conversation_holder')->where('conversation_id', $talk['conversation'])->value('holder_user_id'));
    }

    public function test_a_file_with_its_caption(): void
    {
        $talk = $this->talk($this->number);
        $reply = $this->reply($this->agent, $talk, ['kind' => ReplyService::FILE, 'text' => 'The plan', 'file' => $this->chosenFile('خطة.pdf', self::PDF)], answers: $talk['message']);
        $sha = hash('sha256', self::PDF);
        $this->assertSame(
            ['media', 'The plan', "tenants/{$this->tenant->id}/media/".substr($sha, 0, 2)."/{$sha}", 'application/pdf', 'خطة.pdf', strlen(self::PDF), $talk['message']],
            [$reply->kind, $reply->body, $reply->media_storage_key, $reply->media_mime_type, $reply->media_file_name, $reply->media_size_bytes, $reply->reply_to_message_id],
        );
    }

    public function test_a_template_with_its_values_and_its_picture(): void
    {
        $template = $this->messageTemplate($this->number, ['category' => 'marketing', 'components' => [
            ['type' => 'HEADER', 'format' => 'DOCUMENT'], ['type' => 'BODY', 'text' => 'Dear {{1}}, the new courses are here.'],
        ]]);
        $reply = $this->reply($this->agent, $this->talk($this->number), [
            'kind' => ReplyService::TEMPLATE, 'template' => $template->id, 'values' => ['body_0' => 'Sara'], 'file' => $this->chosenFile('plan.pdf', self::PDF),
        ]);
        $this->assertSame(['template', $template->id, 'marketing', null, 'application/pdf'], [$reply->kind, $reply->message_template_id, $reply->purpose, $reply->body, $reply->media_mime_type]);
        $this->assertSame(['body' => ['Sara']], json_decode($reply->template_params, true));
    }

    /** T2: the request that comes twice is answered before the question whose conversation it is. */
    public function test_the_same_request_again(): void
    {
        $talk = $this->talk($this->number);
        $message = ['kind' => ReplyService::TEXT, 'text' => 'Planted reply'];
        $first = $this->reply($this->agent, $talk, $message, $request = (string) Str::uuid());
        $this->changeRow('conversations', $talk['conversation'], ['assignee_user_id' => $this->manager->id]);
        $this->assertSame($first->id, $this->reply($this->agent, $talk, $message, $request)->id);
        $this->assertSame(1, OutboundMessage::query()->where('conversation_id', $talk['conversation'])->count());
    }

    /** T3: whoever may assign answers in a colleague's conversation, and it stays theirs. Nobody else does. */
    public function test_a_colleagues_conversation(): void
    {
        $colleague = User::factory()->create(['name' => 'Sara']);
        $this->addMember($this->tenant, $colleague);
        $talk = $this->talk($this->number, holder: $colleague);
        $message = ['kind' => ReplyService::TEXT, 'text' => 'Planted reply'];
        try {
            $this->reply($this->agent, $talk, $message);
            $this->fail('Not refused.');
        } catch (InboxRefused $e) {
            $this->assertSame(['already_assigned', "\u{2068}Sara\u{2069} has this conversation."], [$e->why, $e->getMessage()]);
        }
        $this->assertSame($this->manager->id, $this->reply($this->manager, $talk, $message)->author_user_id);
        $this->assertSame($colleague->id, DB::table('conversations')->where('id', $talk['conversation'])->value('assignee_user_id'));
    }
}

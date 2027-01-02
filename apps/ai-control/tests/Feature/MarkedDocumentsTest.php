<?php

namespace Tests\Feature;

use App\Livewire\InboxConversation;
use App\Models\ChannelNumber;
use App\Models\Tenant;
use App\Models\User;
use App\Services\FeatureService;
use App\Services\InboxRefused;
use App\Services\InboxService;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Storage;
use Livewire\Livewire;
use Tests\Feature\Concerns\SeedsChannels;
use Tests\Feature\Concerns\SeedsInbox;
use Tests\Support\SignsIn;
use Tests\TestCase;

/**
 * CM-M3 T1741 (FR-1636…FR-1638, SC-1607; specs/024 contracts/files.md M): a marked document opens for who has the conversation and for who holds
 * `inbox.marked_documents`, and never without its entry in the history. Who may mark and clear is in `InboxAccessTest`.
 */
class MarkedDocumentsTest extends TestCase
{
    use DatabaseTransactions;
    use SeedsChannels;
    use SeedsInbox;
    use SignsIn;

    private const CARD = "\xFF\xD8\xFF\xE0 planted card";

    private Tenant $tenant;

    private User $sara;

    private User $omar;

    private ChannelNumber $number;

    /** @var array<string, int> */
    private array $talk;

    private int $file;

    protected function setUp(): void
    {
        parent::setUp();
        Storage::fake('media');
        $this->tenant = $this->tenant('leakage-two');
        app(FeatureService::class)->switchOrganisation($this->superAdmin(), $this->tenant, 'inbox', true);
        $this->addMember($this->tenant, $this->sara = User::factory()->create(['name' => 'Sara']));
        $this->addMember($this->tenant, $this->omar = User::factory()->create(['name' => 'Omar']));
        $manager = $this->managerOf($this->tenant);
        $this->number = $this->number($manager, $this->tenant, $this->connectedAccount($manager, $this->tenant, $this->app_($this->tenant, $manager)));
        $this->talk = $this->talk($this->number, holder: $this->sara);
        $this->file = $this->sentFile($this->talk, type: 'image/jpeg', content: self::CARD, fileName: 'planted name.jpg')['attachment'];
    }

    private function address(): string
    {
        return "/admin/{$this->tenant->slug}/attachments/{$this->file}";
    }

    private function mark(?string $kind = 'identity_document'): void
    {
        $this->changeRow('message_attachments', $this->file, ['sensitive_kind' => $kind, 'marked_by_user_id' => $this->omar->id, 'marked_at' => $this->ago(0)]);
    }

    /** @return list<array{int, string}> who opened it, and everything that the entry holds besides */
    private function openings(): array
    {
        return DB::table('audit_events')->where('tenant_id', $this->tenant->id)->where('action', 'document.opened')->where('subject_type', 'attachment')->where('subject_id', $this->file)
            ->orderBy('id')->get()->map(fn (object $row): array => [$row->actor_user_id, $row->metadata])->all();
    }

    /** What the page of this person says about the file. */
    private function page(User $as): string
    {
        $this->nextRequest();
        $this->openPanel($as, $this->tenant);
        $this->inOrganisation($this->tenant);

        return Livewire::test(InboxConversation::class, ['conversation' => $this->talk['conversation']])->assertOk()->html();
    }

    /** SC-1607, M3, M4: the address that somebody copied before is asked again each time. */
    public function test_a_copied_address_after_the_mark(): void
    {
        foreach ([$this->omar, $this->sara] as $agent) {
            $this->actingAs($agent)->get($this->address())->assertOk();
        }
        $this->assertSame([], $this->openings());

        $this->mark();
        $this->actingAs($this->omar)->get($this->address())->assertForbidden();
        $this->assertSame([], $this->openings());
        $response = $this->actingAs($this->sara)->get($this->address())->assertOk();
        // Before its first byte has left.
        $this->assertSame([[$this->sara->id, '{}']], $this->openings());
        $this->assertSame(self::CARD, $response->streamedContent());

        // Given away, and then resolved, when nobody has it.
        $this->changeRow('conversations', $this->talk['conversation'], ['assignee_user_id' => $this->omar->id]);
        $this->actingAs($this->sara)->get($this->address())->assertForbidden();
        $this->actingAs($this->omar)->get($this->address())->assertOk();
        $this->changeRow('conversations', $this->talk['conversation'], ['status' => 'resolved', 'resolved_at' => $this->ago(0)]);
        $this->actingAs($this->omar)->get($this->address())->assertForbidden();

        $trusted = $this->signInWith(['inbox.view', 'inbox.marked_documents'], $this->tenant);
        $boss = $this->superAdmin();
        foreach ([$trusted, $boss] as $person) {
            $this->actingAs($person)->get($this->address())->assertOk();
        }
        $this->actingAs($this->signInWith(['inbox.marked_documents'], $this->tenant))->get($this->address())->assertForbidden();
        $this->assertSame([$this->sara->id, $this->omar->id, $trusted->id, $boss->id], array_column($this->openings(), 0));
    }

    /** M4, N3. */
    public function test_no_byte_without_its_entry(): void
    {
        $this->mark();
        config(['app.debug' => false]); // Otherwise the page of the error shows this test.
        DB::statement("CREATE TEMP TABLE audit_events (LIKE public.audit_events INCLUDING ALL, CONSTRAINT refuses_it CHECK (action <> 'document.opened'))");
        $response = $this->actingAs($this->sara)->get($this->address())->assertInternalServerError();
        $this->assertStringNotContainsString('planted card', (string) $response->getContent());
        DB::statement('DROP TABLE pg_temp.audit_events');
        $this->assertSame([], $this->openings());
    }

    /** M5: so one opening is one entry, and nobody reads it in parts that say less. */
    public function test_a_marked_file_is_given_whole(): void
    {
        $part = ['Range' => 'bytes=0-1'];
        $this->actingAs($this->sara)->get($this->address(), $part)->assertStatus(206);
        $this->mark();
        $response = $this->actingAs($this->sara)->get($this->address(), $part)->assertOk()->assertHeaderMissing('Content-Range')->assertHeader('Accept-Ranges', 'none');
        $this->assertSame(self::CARD, $response->streamedContent());
        $this->assertCount(1, $this->openings());
    }

    /** M2: for who may not open it neither its address nor its name is in the page. Who may, has to press. */
    public function test_a_placeholder_stands_in_its_place(): void
    {
        $this->assertMatchesRegularExpression('~<img[^>]+attachments/'.$this->file.'"~', $this->page($this->omar));
        $this->mark('payment_receipt');
        foreach ([[$this->omar, false], [$this->sara, true]] as [$person, $mayOpen]) {
            $html = $this->page($person);
            $this->assertStringContainsString('Payment receipt', $html);
            $this->assertStringNotContainsString('planted name', $html);
            $this->assertDoesNotMatchRegularExpression('~<img[^>]+attachments/~', $html);
            $this->assertSame($mayOpen, str_contains($html, "attachments/{$this->file}"));
        }
        $this->assertSame([], $this->openings());
    }

    /** M6: an agent marks, and after that only the permission changes the kind. The history says which mark it was. */
    public function test_another_kind_needs_the_permission(): void
    {
        $this->inOrganisation($this->tenant);
        $inbox = app(InboxService::class);
        $mark = fn (User $by, ?string $kind) => $inbox->mark($by, $this->tenant, $this->talk['conversation'], $this->file, $kind);
        $mark($this->omar, 'identity_document');
        foreach (['payment_receipt', null] as $kind) {
            try {
                $mark($this->sara, $kind);
                $this->fail('Not refused.');
            } catch (InboxRefused $e) {
                $this->assertSame('not_allowed', $e->why);
            }
        }
        $trusted = $this->signInWith(['inbox.view', 'inbox.marked_documents'], $this->tenant);
        $mark($trusted, 'payment_receipt');
        $mark($trusted, 'payment_receipt');
        $mark($trusted, null);
        $this->assertSame(
            [['document.marked', $this->omar->id, '{"document_kind": "identity_document"}'], ['document.marked', $trusted->id, '{"document_kind": "payment_receipt"}'], ['document.mark_cleared', $trusted->id, '{}']],
            DB::table('audit_events')->where('tenant_id', $this->tenant->id)->where('subject_type', 'attachment')->where('subject_id', $this->file)
                ->orderBy('id')->get()->map(fn (object $row): array => [$row->action, $row->actor_user_id, $row->metadata])->all(),
        );
    }
}

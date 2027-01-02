<?php

namespace Tests\Feature;

use App\Livewire\InboxConversation;
use App\Models\ChannelNumber;
use App\Models\Tenant;
use App\Models\User;
use App\Services\ChannelService;
use App\Services\FeatureService;
use App\Support\ShownFile;
use Dom\Element;
use Dom\HTMLDocument;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use Illuminate\Support\Facades\Storage;
use Livewire\Livewire;
use Tests\Feature\Concerns\SeedsChannels;
use Tests\Feature\Concerns\SeedsInbox;
use Tests\Support\SignsIn;
use Tests\TestCase;

/**
 * CM-M3 T1740 (FR-1633, FR-1634, SC-1606; specs/024 contracts/files.md V1, V5, R1, R2, R4): what a file is called when it is downloaded, how it stands
 * in a conversation, and who gets the file of a reply. What a customer's file is taken for is in `AttachmentDownloadTest`.
 */
class ShownFileTest extends TestCase
{
    use DatabaseTransactions;
    use SeedsChannels;
    use SeedsInbox;
    use SignsIn;

    private const JPEG = "\xFF\xD8\xFF\xE0 planted";

    private Tenant $tenant;

    private User $agent;

    private ChannelNumber $number;

    protected function setUp(): void
    {
        parent::setUp();
        Storage::fake('media');
        $this->tenant = $this->tenant('leakage-two');
        app(FeatureService::class)->switchOrganisation($this->superAdmin(), $this->tenant, 'inbox', true);
        $this->addMember($this->tenant, $this->agent = User::factory()->create());
        $this->number = $this->numberOf($this->tenant);
    }

    private function numberOf(Tenant $tenant): ChannelNumber
    {
        $manager = $this->managerOf($tenant);
        $number = $this->number($manager, $tenant, $this->connectedAccount($manager, $tenant, $this->app_($tenant, $manager)));
        app(ChannelService::class)->switchSending($manager, $tenant, $number->id, true);

        return $number;
    }

    /** R4: what a stranger called it can look like something else, or be no name at all. */
    public function test_a_harmful_name(): void
    {
        $pdf = '%PDF-1.7';
        foreach ([
            // What it is called, how it begins, and the name that is given out.
            ['../../etc/passwd', $pdf, 'passwd.pdf'],
            ['C:\\Windows\\run.exe', $pdf, 'run.exe.pdf'],
            ["photo\u{202E}gpj.exe", self::JPEG, 'photogpj.exe.jpg'],
            ["bill\r\nSet-Cookie: a=b.pdf", $pdf, 'bill Set-Cookie: a=b.pdf'],
            ["in\u{200B}vo\0ice.PDF", $pdf, 'invoice.PDF'],
            ['.htaccess', $pdf, 'htaccess.pdf'],
            ['photo.html', self::JPEG, 'photo.html.jpg'],
            ['photo.jpg', '<script>', 'attachment-812.bin'],
            ['run.exe', 'MZ', 'attachment-812.bin'],
            ['plan.docm', "PK\x03\x04", 'attachment-812.bin'],
            ['plan.docx', "PK\x03\x04", 'plan.docx'],
            ['notes.txt', 'Words', 'notes.txt'],
            ['notes.txt', "Wo\0rds", 'attachment-812.bin'],
            ["\u{200B}\u{202E} ..", self::JPEG, 'attachment-812.jpg'],
            [null, $pdf, 'attachment-812.pdf'],
            ['خطة الدورة.pdf', $pdf, 'خطة الدورة.pdf'],
            [str_repeat('ص', 300).'.pdf', $pdf, str_repeat('ص', 96).'.pdf'],
        ] as [$called, $begins, $name]) {
            $this->assertSame($name, ShownFile::name($called, $begins, 'attachment-812'));
        }
    }

    /** V1, V2: the page chooses by the announced type, and nothing that could run has a place in it. */
    public function test_how_a_file_stands_in_the_conversation(): void
    {
        $talk = $this->talk($this->number);
        foreach ([
            ['image', 'image/jpeg', 'img'], ['sticker', 'image/webp', 'img'], ['audio', 'audio/ogg; codecs=opus', 'audio'], ['audio', 'audio/mp4', 'audio'], ['video', 'video/mp4', 'video'],
            ['image', 'image/svg+xml', null], ['document', 'text/html', null], ['document', 'application/pdf', null], ['video', 'video/3gpp', null],
        ] as [$kind, $type, $tag]) {
            $file = $this->sentFile($talk, $kind, $type, 'planted');
            $address = "/admin/{$this->tenant->slug}/attachments/{$file['attachment']}";
            $item = $this->item($talk, "message-{$file['message']}");
            $shown = $item->querySelector('img, audio, video, iframe, object, embed');
            $this->assertSame([$tag, $tag === null ? null : $address], [$shown === null ? null : strtolower($shown->tagName), $shown === null ? null : parse_url($shown->getAttribute('src'), PHP_URL_PATH)], $type);
            $this->assertSame($address, parse_url($item->querySelector('a[data-downloads]')->getAttribute('href'), PHP_URL_PATH), $type);
        }
        // V5: what is not there has no address.
        foreach ([
            'pending' => 'The file is on its way.', 'expired' => 'The file is no longer available.', 'purged' => 'The file is no longer available.',
            'rejected' => 'The file was not stored: it is not what WhatsApp announced.',
        ] as $state => $says) {
            $item = $this->item($talk, "message-{$this->sentFile($talk, state: $state)['message']}");
            $this->assertStringContainsString($says, $item->textContent);
            $this->assertNull($item->querySelector('img, [href], [src]'), $state);
        }
    }

    /** R1, R2, FR-1651: the file of a reply, for who sees the inbox, and once it is in the media store. */
    public function test_the_file_of_a_reply(): void
    {
        $sent = function (ChannelNumber $number, bool $isStored): string {
            $hash = hash('sha256', $content = self::JPEG.random_int(0, PHP_INT_MAX));
            $key = "tenants/{$number->tenant_id}/media/".substr($hash, 0, 2)."/{$hash}";
            if ($isStored) {
                Storage::disk('media')->put($key, $content);
            }

            return (string) $this->replied($this->talk($number), $this->agent, more: [
                'kind' => 'media', 'body' => null, 'media_storage_key' => $key, 'media_mime_type' => 'image/jpeg', 'media_file_name' => 'plan.jpg', 'media_size_bytes' => strlen($content),
            ]);
        };
        $other = $this->tenant();
        app(FeatureService::class)->switchOrganisation($this->superAdmin(), $other, 'inbox', true);
        $theirs = $sent($this->numberOf($other), true);
        [$ours, $waits] = [$sent($this->number, true), $sent($this->number, false)];
        $text = (string) $this->replied($this->talk($this->number), $this->agent);
        $here = "/admin/{$this->tenant->slug}/sent-files";

        $this->get("{$here}/{$ours}")->assertRedirect('/admin/login');
        $this->actingAs($this->agent);
        $this->get("{$here}/{$ours}")->assertOk()->assertHeader('Content-Type', 'image/jpeg')->assertHeader('Content-Disposition', "attachment; filename=reply-{$ours}.jpg; filename*=utf-8''plan.jpg");
        foreach ([$waits, $text, $theirs, '0', 'x'] as $none) {
            $this->get("{$here}/{$none}")->assertNotFound();
        }
        $this->get("/admin/{$other->slug}/sent-files/{$theirs}")->assertNotFound();

        $this->actingAs($this->signInWith(['inbox.reply', 'inbox.manage'], $this->tenant));
        $this->get("{$here}/{$ours}")->assertForbidden();
    }

    private function item(array $talk, string $key): Element
    {
        $this->nextRequest();
        $this->openPanel($this->agent, $this->tenant);
        $this->inOrganisation($this->tenant);
        $page = Livewire::test(InboxConversation::class, ['conversation' => $talk['conversation']])->assertOk();

        return HTMLDocument::createFromString($page->html(), LIBXML_NOERROR)->querySelector("[data-item={$key}]");
    }
}

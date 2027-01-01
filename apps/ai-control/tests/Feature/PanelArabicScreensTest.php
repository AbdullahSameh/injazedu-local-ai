<?php

namespace Tests\Feature;

use App\Filament\Pages\ChannelNumberDetails;
use App\Filament\Pages\Channels;
use App\Filament\Pages\Labelling;
use App\Filament\Pages\LabelRoundDetails;
use App\Filament\Pages\LabelRounds;
use App\Filament\Pages\LiveAttentionQueue;
use App\Filament\Pages\MetaAppDetails;
use App\Filament\Pages\MetaApps;
use App\Filament\Pages\WhatsappAccountDetails;
use App\Filament\Resources\Incidents\Pages\ListIncidents;
use App\Filament\Resources\Incidents\Support\IncidentDisplay;
use App\Filament\Resources\Moderators\Pages\CreateModerator;
use App\Filament\Support\ModelView;
use App\Models\User;
use App\Models\VaultSecret;
use App\Services\ChannelService;
use App\Services\MetaAppService;
use App\Services\SecretService;
use Filament\Actions\Testing\TestAction;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use Livewire\Livewire;
use PHPUnit\Framework\Attributes\DataProvider;
use Tests\Feature\Concerns\SeedsChannels;
use Tests\Feature\Concerns\SeedsChannelStatus;
use Tests\Feature\Concerns\SeedsLabelRounds;
use Tests\TestCase;
use Tests\Support\SignsIn;

/**
 * Every panel screen in Arabic (`tg-panel-bilingual-plan.md` §3-§5): rendered right to left under
 * the `panel_locale` cookie with its own Arabic title, the same screen still English without it,
 * and the wording promises the English carries — "self-reported", never a probability.
 *
 * Amended by PF-M3.1 (2026-12-20), FR-953, A4. Follow the redirect from the old address.
 */
class PanelArabicScreensTest extends TestCase
{
    use SeedsChannels;
    use SeedsChannelStatus;
    use SeedsLabelRounds;
    use SignsIn;

    use DatabaseTransactions;

    /** @return array<string, array{0: string, 1: string, 2: string}> path, Arabic title, English title */
    public static function screens(): array
    {
        return [
            'live attention queue' => ['/admin/live-attention-queue', 'قائمة المتابعة المباشرة', 'Live Attention Queue'],
            'incidents' => ['/admin/incidents', 'المخالفات', 'Incidents'],
            'possible violations' => ['/admin/possible-violations', 'مخالفات محتملة', 'Possible Violations'],
            'classification accuracy' => ['/admin/classification-accuracy', 'دقة التصنيف', 'Classification Accuracy'],
            'groups' => ['/admin/telegram-chats', 'المجموعات', 'Telegram Chats'],
            'moderators' => ['/admin/moderators', 'المشرفون', 'Moderators'],
            'model profiles' => ['/admin/model-profiles', 'ملفات النماذج', 'Model Profiles'],
            'users' => ['/admin/users', 'المستخدمون', 'Users'],
            // PF-M3.2 T1032 (FR-1027): new screens have no old address to follow.
            'system health' => ['/admin/injazedu/system-health', 'صحة النظام', 'System health'],
            'system audit history' => ['/admin/injazedu/system-audit-history', 'سجل التغييرات', 'Audit history'],
            'audit history' => ['/admin/injazedu/audit-history', 'سجل التغييرات', 'Audit history'],
            // DE-M1a T1137 (FR-1133, SC-1110).
            'labelling' => ['/admin/injazedu/labelling', 'وسم رسائل المجموعة', 'Label messages'],
            'label rounds' => ['/admin/injazedu/label-rounds', 'جولات الوسم', 'Label rounds'],
            // PF-M4b T1449 (FR-1440).
            'channels' => ['/admin/injazedu/channels', 'القنوات', 'Channels'],
            'meta apps' => ['/admin/injazedu/meta-apps', 'تطبيقات Meta', 'Meta apps'],
            // CM-M3 (FR-1655).
            'inbox' => ['/admin/injazedu/inbox', 'صندوق الوارد', 'Inbox'],
        ];
    }


    #[DataProvider('screens')]
    public function test_each_screen_renders_in_arabic_right_to_left(string $path, string $arabic, string $english): void
    {
        // Amended by PF-M3.1 (2026-12-20), FR-953: two of the screens are Platform screens (X2).
        $this->signInAsSuperAdmin();

        $this->withCookie('panel_locale', 'ar')
            ->followingRedirects()->get($path)
            ->assertOk()
            ->assertSee('dir="rtl"', false)
            ->assertSee($arabic)
            ->assertSee('ذكاء الإشراف')
            ->assertDontSee('Moderation Intelligence');
    }

    #[DataProvider('screens')]
    public function test_each_screen_stays_english_without_a_choice(string $path, string $arabic, string $english): void
    {
        $this->signInAsSuperAdmin();

        $this->followingRedirects()->get($path)
            ->assertOk()
            ->assertSee('dir="ltr"', false)
            ->assertSee($english)
            ->assertDontSee($arabic);
    }

    /** PF-M4b T1449 (FR-1440): with everything on them, the three pages keep only Meta's own words in Latin letters. */
    public function test_the_channel_screens_have_no_english_left_in_arabic(): void
    {
        $superAdmin = $this->signInAsSuperAdmin();
        $shared = $this->app_(null, $superAdmin, 'مشترك');
        app(MetaAppService::class)->give($superAdmin, $shared, $this->tenant());
        $app = $this->app_($this->tenant(), $superAdmin, 'تطبيقنا');
        app(SecretService::class)->set($superAdmin, $this->tenant(), $app, 'another-value', leaked: false);
        $token = app(ChannelService::class)->addToken($superAdmin, $this->tenant(), $app->id, 'token-value');
        $this->changeRow('channel_tokens', $token->id, [
            'checked_secret_id' => VaultSecret::where('token_id', $token->id)->sole()->id, 'checked_at' => $this->ago(60), 'expires_at' => $this->ago(-3 * 86400),
        ]);
        $account = $this->account($superAdmin, $this->tenant(), $app, 'الحساب', $token->id);
        app(ChannelService::class)->connect($superAdmin, $this->tenant(), $account->id, $shared->id, null);
        $this->account($this->managerOf($this->tenant()), $this->tenant(), $shared, 'ينتظر');
        $number = $this->number($superAdmin, $this->tenant(), $this->connectIt($superAdmin, $account), 'القبول');
        $this->metaAnswers($account, ['subscribed' => false, 'tried_at' => $this->ago(30), 'tried_code' => 'no_answer', 'blocked_reason' => 'account_restricted', 'blocked_since' => $this->ago(60)], ago: 60);
        $this->metaLists($account, $number->external_id, ['registered' => false, 'verified_name' => 'اسم في ميتا', 'status' => null]);
        $this->metaLists($account, more: ['verified_name' => 'رقم آخر', 'status' => null, 'quality' => 'RED']);
        // T1571: the templates, the limit, the warnings and the last day of a number.
        foreach (range(1, 55) as $i) {
            $this->writeRow('message_templates', [
                'tenant_id' => $this->tenant()->id, 'whatsapp_account_id' => $account->id, 'meta_template_id' => $this->metaId(), 'name' => "0{$i}",
                'language' => 'ar', 'category' => 'other', 'content_hash' => hash('sha256', "{$i}"), 'status' => 'APPROVED', 'quality' => 'GREEN',
                'components' => [['type' => 'BODY', 'text' => 'نص القالب']],
            ]);
        }
        $counts = ['signatures_refused_1h' => 1, 'unreadable_1h' => 1, 'last_delivery_at' => now(), 'unknown_account_7d' => 1, 'unowned_kept' => 1];
        $this->addressStatus($app->mainAddress->id, more: $counts);
        $this->addressStatus($shared->mainAddress->id, age: 900, more: $counts);
        app()->setLocale('ar');

        foreach ([
            Livewire::test(Channels::class)->html(),
            // Amended by CM-M2 (2026-12-30), FR-1562: the two new pages, and the questions of their acts.
            Livewire::test(ChannelNumberDetails::class, ['number' => (string) $number->id])->html(),
            Livewire::test(WhatsappAccountDetails::class, ['account' => (string) $account->id])->html(),
            ...array_map(fn (string $action): string => Livewire::test(Channels::class)->mountAction(TestAction::make($action)->arguments([
                'number' => $number->id, 'account' => $account->id, 'waba_id' => $account->waba_id, 'address' => $app->mainAddress->id, 'on' => false,
                'connection' => $account->connections()->where('for_sending', true)->sole()->id,
            ]))->getMountedActionModalHtml(), ['register_number', 'switch_sending', 'switch_receiving', 'connect_account', 'subscribe_again']),
            Livewire::test(MetaApps::class)->html(),
            Livewire::test(MetaAppDetails::class, ['app' => (string) $shared->id])->html(),
        ] as $html) {
            $html = str_replace([$app->mainAddress->url(), $shared->mainAddress->url(), $superAdmin->name, $number->timezone, $this->tenant()->name, ...VaultSecret::pluck('fingerprint')], '', $html);
            // Alpine's attributes hold code with ">" in it, so the attributes go first.
            $html = preg_replace(['~<!--.*?-->~s', '~\s[\w:.@-]+="[^"]*"~s'], ' ', $html);
            $text = preg_replace('~<(script|style|svg)\b.*?</\1>|<[^>]*>~s', ' ', $html);
            preg_match_all('~[A-Za-z]{2,}~', html_entity_decode($text), $latin);
            $this->assertSame([], array_values(array_diff(array_unique($latin[0]), ['Meta', 'WABA', 'ID', 'Messaging', 'account', 'WhatsApp', 'Configuration', 'Verify', 'and', 'save', 'System', 'User', 'PIN',
                // Amended by CM-M2 (2026-12-30): the name of Meta's page in a warning (R4), and Meta's words for a template (R8).
                'Business', 'Support', 'Home', 'ar', 'APPROVED', 'OTHER'])));
        }
    }

    /** DE-M1a T1137 (SC-1110): with a burst and a drawn round on them, both screens have no English sentence left. */
    public function test_the_labelling_screens_have_no_english_left_in_arabic(): void
    {
        $this->shadowLabelTables();
        $group = $this->labelGroup(['title' => 'مجموعة']);
        $round = $this->labelRound('ready', ['group_id' => $group->id]);
        $stratum = $this->labelStratum($round, sampled: 2);
        $say = fn (string $at, array $more = []) => $this->labelMessage($group, $this->labelPerson(), $at, 'نص', $more);
        $this->labelSample($round, $stratum, [$say('2026-12-10 10:00', ['media_kind' => 'photo'])], [$say('2026-12-10 09:00', ['is_from_moderator' => true])], [$say('2026-12-10 09:55')]);
        $disputed = $this->labelSample($round, $stratum, [$say('2026-12-11 10:00')], needed: 2);
        $this->plantLabel($disputed, User::factory()->create(), 'yes', true);
        $this->plantLabel($disputed, User::factory()->create(), 'no');
        $this->signInAsSuperAdmin();
        app()->setLocale('ar');

        foreach ([
            Livewire::test(Labelling::class)->set('answers.needs_team', 'yes'),
            Livewire::test(LabelRounds::class),
            Livewire::test(LabelRoundDetails::class, ['round' => (string) $round->number]),
        ] as $page) {
            $text = preg_replace('~<(script|style|svg)\b.*?</\1>|<!--.*?-->|<[^>]*>~s', ' ', $page->html());
            preg_match_all('~[A-Za-z]{2,}~', html_entity_decode($text), $latin);
            $this->assertSame([], array_values(array_unique($latin[0])));
        }
    }

    public function test_confidence_stays_self_reported_in_arabic(): void
    {
        app()->setLocale('ar');

        $confidence = ModelView::confidence('0.950');

        $this->assertSame('ثقة يقدّرها النموذج بنفسه 0.950', $confidence);
    }

    public function test_no_arabic_entry_calls_anything_a_probability_or_a_percentage(): void
    {
        $arabic = json_decode((string) file_get_contents(lang_path('ar.json')), true, flags: JSON_THROW_ON_ERROR);

        foreach ($arabic as $english => $line) {
            $this->assertDoesNotMatchRegularExpression('/احتمال|أرجحية|نسبة مئوية/u', $line, $english);
            if (! str_contains($english, '%')) {
                $this->assertStringNotContainsString('%', $line, $english);
            }
        }
    }

    /**
     * Carbon has no Arabic short units: with Laravel's English fallback, a short duration would
     * read "20m" on an Arabic screen. Arabic gets the full words; English keeps its short form.
     */
    public function test_durations_read_in_arabic_words(): void
    {
        $this->assertSame('20m', IncidentDisplay::humanDuration(1200));
        $this->assertSame('20m', (new LiveAttentionQueue)->humanDuration(1200));
        $this->assertSame('20m', (new ListIncidents)->humanDuration(1200));

        app()->setLocale('ar');

        foreach ([
            IncidentDisplay::humanDuration(1200),
            (new LiveAttentionQueue)->humanDuration(1200),
            (new ListIncidents)->humanDuration(1200),
        ] as $duration) {
            $this->assertStringContainsString('دقيقة', $duration);
            $this->assertDoesNotMatchRegularExpression('/[A-Za-z]/', $duration);
        }
    }

    public function test_validation_messages_are_arabic(): void
    {
        $this->signInAsModerator();
        app()->setLocale('ar');

        $component = Livewire::test(CreateModerator::class)
            ->fillForm(['display_name' => '', 'identity_source' => 'placeholder', 'tg_user_id' => ''])
            ->call('create')
            ->assertHasFormErrors(['display_name' => 'required']);

        $this->assertSame('حقل الاسم المعروض مطلوب.', $component->errors()->first('data.display_name'));
    }
}

<?php

namespace App\Filament\Pages;

use App\Models\User;
use App\Services\MailTest;
use App\Services\SignInRefused;
use App\Services\SignInSecurity;
use App\Services\SignInSettings;
use BackedEnum;
use Filament\Actions\Action;
use Filament\Facades\Filament;
use Filament\Forms\Components\OneTimeCodeInput;
use Filament\Forms\Components\Select;
use Filament\Forms\Components\TextInput;
use Filament\Notifications\Notification;
use Filament\Pages\Page;
use Filament\Schemas\Components\Callout;
use Filament\Schemas\Components\Section;
use Filament\Schemas\Components\Text;
use Filament\Schemas\Schema;
use Filament\Support\Icons\Heroicon;
use Illuminate\Support\Facades\Gate;
use UnitEnum;

/**
 * System security (PF-M3.1 T955, FR-939, FR-940, FR-943, S12, M4, M5): the platform's sign-in switches, the mail test,
 * and the super admin minimum. A Platform screen, so only the super admin mark opens it. Every control is an action with
 * its own audit event; the settings it shows are read from the database on every render, so a change shows at once.
 * Mail settings themselves live in the server's `.env` (M6): the screen shows the sender and whether the test passed.
 */
class SystemSecurity extends Page
{
    protected static ?int $navigationSort = 107;

    protected static ?string $slug = 'system-security';

    protected static string|BackedEnum|null $navigationIcon = Heroicon::OutlinedShieldCheck;

    public static function canAccess(): bool
    {
        return Gate::allows('platform');
    }

    public static function getNavigationGroup(): string|UnitEnum|null
    {
        return __('Platform');
    }

    public static function getNavigationLabel(): string
    {
        return __('System security');
    }

    public function getTitle(): string
    {
        return __('System security');
    }

    public function content(Schema $schema): Schema
    {
        $security = app(SignInSecurity::class);
        $mail = app(MailTest::class);

        return $schema->components([
            Callout::make(__('Super admins may sign in with the password alone'))
                ->description(__('While the super admin minimum is level 1, one stolen password would open every organisation. Nothing is forced; consider level 2 or 3 once mail is tested.'))
                ->warning()
                ->visible(fn (): bool => $security->switches()['super_admin_min_level'] === 1),
            Callout::make(__('A new mail test is due'))
                ->description(__('The mail settings changed since the last confirmed test. Email codes stay on, but send a new test to be sure they still arrive.'))
                ->warning()
                ->visible(fn (): bool => $mail->isDue() && $security->emailCodeEnabled()),
            Section::make(__('Sign-in methods'))
                ->description(__('The password is always the first step. The switches decide what can come after it; they apply from the next sign-in, and sessions that no longer meet the rules are asked to sign in again.'))
                ->schema([
                    Text::make(fn (): string => __('Authenticator app: :state', ['state' => $security->appEnabled() ? __('on') : __('off')]))->badge()
                        ->color(fn (): string => $security->appEnabled() ? 'success' : 'gray'),
                    Text::make(fn (): string => __('Email codes: :state', ['state' => $security->emailCodeEnabled() ? __('on') : __('off')]))->badge()
                        ->color(fn (): string => $security->emailCodeEnabled() ? 'success' : 'gray'),
                ]),
            Section::make(__('Mail test'))
                ->description(__('Email codes can be switched on only after a test code was typed in. The test stays valid until the mail settings change.'))
                ->schema([
                    Text::make(fn (): string => __('Sender: :address', ['address' => (string) config('mail.from.address')])),
                    Text::make(fn (): string => $mail->refusal() ?? ($mail->isConfirmed()
                        ? __('The test passed on :date.', ['date' => $mail->confirmedAt()?->timezone(config('app.timezone'))->format('Y-m-d H:i')])
                        : ($mail->isDue() ? __('The mail settings changed. A new test is due.') : __('Not tested yet.')))),
                ]),
            Section::make(__('Super admin minimum'))
                ->schema([
                    Text::make(fn (): string => __('Super admins must pass level :level.', ['level' => $security->switches()['super_admin_min_level']])),
                ]),
        ]);
    }

    protected function getHeaderActions(): array
    {
        return [
            $this->configureSwitch(Action::make('switch_app'), SignInSecurity::APP, __('the authenticator app')),
            $this->configureSwitch(Action::make('switch_email_code'), SignInSecurity::EMAIL_CODE, __('email codes')),
            Action::make('send_test_email')
                ->label(__('Send a test email'))
                ->authorize('platform')
                ->action(function (MailTest $mail): void {
                    $sent = $mail->send(Filament::auth()->user());
                    $sent
                        ? Notification::make()->success()->title(__('Test email sent'))->body(__('Type the code it holds, using "Confirm the test code".'))->send()
                        : Notification::make()->danger()->title($mail->refusal() ?? __('We could not send the test email'))->send();
                }),
            Action::make('confirm_test_email')
                ->label(__('Confirm the test code'))
                ->authorize('platform')
                ->schema([OneTimeCodeInput::make('code')->label(__('Code'))->required()])
                ->action(function (array $data, MailTest $mail): void {
                    $mail->confirm(Filament::auth()->user(), (string) ($data['code'] ?? ''))
                        ? Notification::make()->success()->title(__('The test passed'))->send()
                        : Notification::make()->danger()->title(__('That code is wrong or has expired. Send a new test email.'))->send();
                }),
            Action::make('set_super_admin_minimum')
                ->label(__('Super admin minimum'))
                ->authorize('platform')
                ->fillForm(fn (SignInSecurity $security): array => ['level' => $security->switches()['super_admin_min_level']])
                ->schema([
                    Select::make('level')->label(__('Level'))->required()->native(false)->options([
                        1 => __('Level 1: password'),
                        2 => __('Level 2: password and email code'),
                        3 => __('Level 3: password and authenticator'),
                    ]),
                ])
                ->action(function (array $data, SignInSettings $settings): void {
                    try {
                        $settings->setSuperAdminMinimum(Filament::auth()->user(), (int) $data['level']);
                        Notification::make()->success()->title(__('Saved'))->send();
                    } catch (SignInRefused $e) {
                        Notification::make()->danger()->title($e->getMessage())->send();
                    }
                }),
        ];
    }

    /** One switch for one method. Off asks for the password and lists the organisations whose sign-in changes (S12). */
    private function configureSwitch(Action $action, string $method, string $label): Action
    {
        $isOn = fn (): bool => $method === SignInSecurity::APP
            ? app(SignInSecurity::class)->appEnabled()
            : app(SignInSecurity::class)->emailCodeEnabled();

        return $action
            ->label(fn (): string => $isOn() ? __('Switch off :method', ['method' => $label]) : __('Switch on :method', ['method' => $label]))
            ->color(fn (): string => $isOn() ? 'danger' : 'primary')
            ->authorize('platform')
            ->modalHeading(fn (): string => $isOn() ? __('Switch off :method?', ['method' => $label]) : __('Switch on :method?', ['method' => $label]))
            ->modalDescription(function (SignInSettings $settings) use ($isOn, $method): string {
                if (! $isOn()) {
                    return $method === SignInSecurity::EMAIL_CODE
                        ? __('Email codes can be switched on only after the mail test passed. Everyone whose organisation asks for a second step will use them.')
                        : __('Everyone who has set up an authenticator is asked for it again. Nothing they set up was lost.');
                }
                $affected = $settings->affected($method);

                return $affected === []
                    ? __('No organisation depends on it.')
                    : __('Sign-in changes for: :list. Set-ups are kept and work again when the method returns.', ['list' => collect($affected)
                        ->map(fn (array $o): string => $o['name'].' ('.trans_choice(':count member|:count members', $o['members'], ['count' => $o['members']]).')')
                        ->implode(', ')]);
            })
            ->schema(fn (): array => $isOn()
                ? [TextInput::make('password')->label(__('Your password'))->password()->required()->dehydrated()]
                : [])
            ->modalSubmitActionLabel(fn (): string => $isOn() ? __('Switch off') : __('Switch on'))
            ->action(function (array $data, SignInSettings $settings) use ($isOn, $method): void {
                try {
                    $settings->switchMethod(Filament::auth()->user(), $method, ! $isOn(), $data['password'] ?? null);
                    Notification::make()->success()->title(__('Saved'))->send();
                } catch (SignInRefused $e) {
                    Notification::make()->danger()->title($e->getMessage())->send();
                }
            });
    }
}

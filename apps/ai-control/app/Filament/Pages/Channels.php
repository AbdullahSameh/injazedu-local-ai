<?php

namespace App\Filament\Pages;

use App\Filament\Pages\Concerns\ManagesMetaApps;
use App\Models\ChannelNumber;
use App\Models\ChannelToken;
use App\Models\Tenant;
use App\Models\User;
use App\Models\WhatsappAccount;
use App\Models\WhatsappConnection;
use App\Services\ChannelService;
use App\Services\SecretService;
use App\Support\ChannelImpact;
use App\Support\ChannelsOverview;
use App\Support\Permission;
use BackedEnum;
use Filament\Actions\Action;
use Filament\Facades\Filament;
use Filament\Forms\Components\DatePicker;
use Filament\Forms\Components\Select;
use Filament\Forms\Components\TextInput;
use Filament\Pages\Page;
use Filament\Schemas\Components\Utilities\Get;
use Filament\Support\Icons\Heroicon;
use Livewire\Attributes\Locked;
use UnitEnum;

/**
 * Organisation › Channels (PF-M4b FR-1405…FR-1411, FR-1427, FR-1437; specs/022 contracts/channels-panel.md P1, A, C, R): the
 * numbers, WhatsApp accounts, access tokens and Meta apps of one organisation, on one page. Every act goes through a service,
 * which checks the person and the organisation again.
 *
 * Receiving and sending are shown and locked until CM-M2 (R4, N3): the database gives this login no right to switch them on.
 */
class Channels extends Page
{
    use ManagesMetaApps;

    protected static ?int $navigationSort = 94;

    protected static ?string $slug = 'channels';

    protected static string|BackedEnum|null $navigationIcon = Heroicon::OutlinedChatBubbleLeftRight;

    protected string $view = 'filament.pages.channels';

    /** R6: until the page is left. */
    #[Locked]
    public bool $revokeInMeta = false;

    private ?ChannelsOverview $overview = null;

    public static function canAccess(): bool
    {
        return (bool) Filament::auth()->user()?->can(Permission::ChannelsManage->value);
    }

    public static function getNavigationGroup(): string|UnitEnum|null
    {
        return __('Organisation');
    }

    public static function getNavigationLabel(): string
    {
        return __('Channels');
    }

    public function getTitle(): string
    {
        return __('Channels');
    }

    protected function getViewData(): array
    {
        return [
            'overview' => $this->overview(),
            'button' => $this->button(...),
            'superAdmin' => self::person()->isSuperAdmin(),
        ];
    }

    protected function rowActions(): array
    {
        return [
            ...$this->metaAppActions(), ...$this->confirmationActions(),
            ...$this->numberActions(), ...$this->accountActions(), ...$this->tokenActions(),
            $this->addAppAction(Action::make('add_own_app')->label(__('Add own app'))),
        ];
    }

    /** @return list<Action> */
    private function numberActions(): array
    {
        $status = fn (Action $action, string $method, ?string $question = null): Action => $action
            ->authorize(Permission::ChannelsManage->value)
            ->requiresConfirmation()
            ->modalDescription($question)
            ->action(fn (Action $action, array $arguments, ChannelService $channels) => $this->attempt($action,
                fn () => $channels->{$method}(self::person(), self::organisation(), $this->numberOf($arguments)->getKey())));

        return [
            Action::make('add_number')
                ->label(__('Add number'))
                ->authorize(Permission::ChannelsManage->value)
                ->fillForm(fn (): array => ['timezone' => self::organisation()->timezone, 'account' => $this->onlyOption($this->accountOptions())])
                ->schema(fn (): array => $this->numberFields())
                ->action(fn (Action $action, array $data, ChannelService $channels) => $this->attempt($action,
                    fn () => $channels->addNumber(self::person(), self::organisation(), $data['name'], $data['external_id'], (int) $data['account'], $data['timezone']))),

            Action::make('edit_number')
                ->label(__('Edit'))
                ->authorize(Permission::ChannelsManage->value)
                ->fillForm(function (array $arguments): array {
                    $number = $this->numberOf($arguments);

                    return [
                        'name' => $number->display_name, 'external_id' => $number->external_id,
                        'account' => $number->whatsapp_account_id, 'timezone' => $number->timezone,
                    ];
                })
                ->schema(fn (): array => $this->numberFields())
                ->action(fn (Action $action, array $arguments, array $data, ChannelService $channels) => $this->attempt($action,
                    fn () => $channels->changeNumber(self::person(), self::organisation(), $this->numberOf($arguments)->getKey(),
                        $data['name'], $data['external_id'], (int) $data['account'], $data['timezone']))),

            Action::make('number_steps')
                ->label(__('Steps'))
                ->authorize(Permission::ChannelsManage->value)
                ->modalHeading(fn (array $arguments): string => $this->numberOf($arguments)->display_name)
                ->modalContent(fn (array $arguments) => view('filament.pages.channels.steps', [
                    'steps' => $this->overview()->numbers()->firstWhere('id', $this->numberOf($arguments)->getKey())->steps,
                ]))
                ->modalSubmitAction(false),

            $status(Action::make('pause_number')->label(__('Pause')), 'pause',
                __('Nothing is sent from it any more. Customers\' messages keep arriving.')),
            $status(Action::make('resume_number')->label(__('Resume')), 'resume'),
            $status(Action::make('disconnect_number')->label(__('Disconnect'))->color('danger'), 'disconnect',
                __('It neither sends nor receives any more. Messages that customers write meanwhile are not shown here. Its conversations stay, and you can connect it again.')),
            $status(Action::make('reconnect_number')->label(__('Connect again')), 'connectAgain'),
        ];
    }

    /** @return list<Action> */
    private function accountActions(): array
    {
        return [
            Action::make('add_whatsapp_account')
                ->label(__('Add account'))
                ->authorize(Permission::ChannelsManage->value)
                ->fillForm(fn (): array => ['app_id' => $this->onlyOption($this->overview()->appOptions())])
                ->schema(fn (): array => [
                    self::nameField(),
                    // A3: what a super admin adds is confirmed at once, so nobody asks again before it is for ever.
                    $this->wabaField(self::person()->isSuperAdmin() ? ' '.__('What you add here is confirmed at once.').' '.self::forEver() : ''),
                    ...$this->throughApp($this->overview()->appOptions()),
                ])
                ->action(fn (Action $action, array $data, ChannelService $channels) => $this->attempt($action,
                    fn () => $channels->addAccount(self::person(), self::organisation(), $data['name'], $data['waba_id'],
                        (int) $data['app_id'], self::idOrNull($data['token_id'] ?? null)))),

            Action::make('edit_whatsapp_account')
                ->label(__('Edit'))
                ->authorize(Permission::ChannelsManage->value)
                ->fillForm(fn (array $arguments): array => $this->accountOf($arguments)->only(['name', 'waba_id']))
                ->schema(fn (array $arguments): array => [
                    self::nameField(),
                    // A5. A disabled field is not sent, so the act takes the ID from the row.
                    $this->wabaField()->disabled($this->accountOf($arguments)->isConfirmed()),
                ])
                ->action(fn (Action $action, array $arguments, array $data, ChannelService $channels) => $this->attempt($action, function () use ($arguments, $data, $channels) {
                    $account = $this->accountOf($arguments);

                    return $channels->changeAccount(self::person(), self::organisation(), $account->getKey(), $data['name'], $data['waba_id'] ?? $account->waba_id);
                })),

            Action::make('connect_through_app')
                ->label(__('Connect through another app'))
                ->authorize(Permission::ChannelsManage->value)
                ->schema(fn (array $arguments): array => $this->throughApp(array_diff_key($this->overview()->appOptions(),
                    $this->overview()->connections()->where('whatsapp_account_id', $this->accountOf($arguments)->getKey())->keyBy('app_id')->all())))
                ->action(fn (Action $action, array $arguments, array $data, ChannelService $channels) => $this->attempt($action,
                    fn () => $channels->connect(self::person(), self::organisation(), $this->accountOf($arguments)->getKey(),
                        (int) $data['app_id'], self::idOrNull($data['token_id'] ?? null)))),

            Action::make('choose_token')
                ->label(__('Choose the token'))
                ->authorize(Permission::ChannelsManage->value)
                ->fillForm(fn (array $arguments): array => ['token_id' => $this->connectionOf($arguments)->token_id])
                ->schema(fn (array $arguments): array => [$this->tokenField($this->connectionOf($arguments)->app_id)])
                ->action(fn (Action $action, array $arguments, array $data, ChannelService $channels) => $this->attempt($action,
                    fn () => $channels->chooseToken(self::person(), self::organisation(), $this->connectionOf($arguments)->getKey(), self::idOrNull($data['token_id'] ?? null)))),

            Action::make('send_through_app')
                ->label(__('Send through this app'))
                ->authorize(Permission::ChannelsManage->value)
                ->requiresConfirmation()
                ->action(fn (Action $action, array $arguments, ChannelService $channels) => $this->attempt($action,
                    fn () => $channels->chooseSending(self::person(), self::organisation(), $this->connectionOf($arguments)->getKey()))),

            Action::make('end_connection')
                ->label(__('End the connection'))
                ->color('danger')
                ->authorize(Permission::ChannelsManage->value)
                ->requiresConfirmation()
                ->modalDescription(fn (array $arguments): string => __('Deliveries for this account through this app are refused from now on: :list', [
                    'list' => ChannelImpact::ofConnection($this->connectionOf($arguments)),
                ]))
                ->schema(fn (array $arguments): array => ($others = $this->othersThatCanSend($arguments)) === [] ? [] : [
                    Select::make('next_id')->label(__('Choose first through which other app it sends.'))->required()->native(false)->options($others),
                ])
                ->action(fn (Action $action, array $arguments, array $data, ChannelService $channels) => $this->attempt($action,
                    fn () => $channels->endConnection(self::person(), self::organisation(), $this->connectionOf($arguments)->getKey(), self::idOrNull($data['next_id'] ?? null)))),
        ];
    }

    /** @return list<Action> */
    private function tokenActions(): array
    {
        return [
            Action::make('add_access_token')
                ->label(__('Add token'))
                ->authorize(Permission::ChannelsManage->value)
                ->modalDescription(__('Use a token of a System User. If it has an end date in Meta, enter it here.'))
                ->fillForm(fn (): array => ['app_id' => $this->onlyOption($this->overview()->appOptions())])
                ->schema(fn (): array => [
                    Select::make('app_id')->label(__('Meta app'))->required()->native(false)->options($this->overview()->appOptions()),
                    self::secretField(__('Access token')),
                    self::endDateField(),
                ])
                ->action(fn (Action $action, array $data, ChannelService $channels) => $this->attempt($action,
                    fn () => $channels->addToken(self::person(), self::organisation(), (int) $data['app_id'], $data['value'], self::dateOrNull($data['expires_on'] ?? null)))),

            Action::make('set_access_token')
                ->label(fn (array $arguments): string => ($arguments['replace'] ?? false) ? __('Replace') : __('Set a value'))
                ->modalHeading(__('Access token'))
                ->modalDescription(__('Use a token of a System User. If it has an end date in Meta, enter it here.'))
                ->authorize(Permission::ChannelsManage->value)
                ->schema([self::secretField(__('Access token')), self::endDateField()])
                ->action(function (Action $action, array $arguments, array $data, SecretService $secrets): void {
                    $secret = $this->outcome($action, fn () => $secrets->set(self::person(), self::organisation(), $this->tokenOf($arguments),
                        $data['value'], expiresOn: self::dateOrNull($data['expires_on'] ?? null)));
                    $this->revokeInMeta = $this->revokeInMeta || $secret->replacedAnotherToken();
                }),

            Action::make('revoke_access_token')
                ->label(__('Revoke'))
                ->color('danger')
                ->authorize(Permission::ChannelsManage->value)
                ->requiresConfirmation()
                ->modalDescription(__('Nothing can be sent with it any more. Customers\' messages keep arriving.'))
                ->action(function (Action $action, array $arguments, SecretService $secrets): void {
                    $this->attempt($action, fn () => $secrets->revoke(self::person(), self::organisation(), $this->tokenOf($arguments)));
                    $this->revokeInMeta = true;
                }),
        ];
    }

    /** @return list<\Filament\Schemas\Components\Component> */
    private function numberFields(): array
    {
        return [
            self::nameField(),
            self::metaIdField('external_id', __('Phone number ID')),
            Select::make('account')->label(__('WhatsApp account'))->required()->native(false)->options($this->accountOptions()),
            Select::make('timezone')->label(__('Time zone'))->required()->searchable()
                ->options(array_combine($zones = timezone_identifiers_list(), $zones)),
        ];
    }

    /**
     * An app, and one of the access tokens for it. The tokens follow the choice of the app, so no secret may stand beside them (S2).
     *
     * @param  array<int, string>  $apps
     * @return list<\Filament\Schemas\Components\Component>
     */
    private function throughApp(array $apps): array
    {
        return [
            Select::make('app_id')->label(__('Meta app'))->required()->native(false)->live()->options($apps)
                ->afterStateUpdated(fn ($set) => $set('token_id', null)),
            $this->tokenField(null),
        ];
    }

    /** For one app, or for the app that is chosen in the same form. */
    private function tokenField(?int $appId): Select
    {
        return Select::make('token_id')->label(__('Access token'))->native(false)->placeholder(__('Not set'))
            ->options(fn (Get $get): array => $this->overview()->tokenOptions($appId ?? self::idOrNull($get('app_id'))));
    }

    private function wabaField(string $more = ''): TextInput
    {
        return self::metaIdField('waba_id', __('WABA ID'))->helperText(__('Meta calls it a Messaging account. Its ID is the WABA ID.').$more);
    }

    private static function endDateField(): DatePicker
    {
        return DatePicker::make('expires_on')->label(__('End date'));
    }

    /** @return array<int, string> */
    private function accountOptions(): array
    {
        return $this->overview()->accounts()->map(fn (WhatsappAccount $account): string => "{$account->name} · {$account->waba_id}")->all();
    }

    /** A7. @return array<int, string> the other open connections, if this one sends */
    private function othersThatCanSend(array $arguments): array
    {
        $connection = $this->connectionOf($arguments);
        if (! $connection->for_sending) {
            return [];
        }

        return $this->overview()->connections()->where('whatsapp_account_id', $connection->whatsapp_account_id)
            ->where('id', '<>', $connection->getKey())
            ->mapWithKeys(fn (WhatsappConnection $other): array => [$other->getKey() => $this->overview()->app($other->app_id)->name])->all();
    }

    /** With one choice the form starts with it. */
    private function onlyOption(array $options): ?int
    {
        return count($options) === 1 ? array_key_first($options) : null;
    }

    private static function idOrNull(mixed $value): ?int
    {
        return filled($value) ? (int) $value : null;
    }

    private static function dateOrNull(?string $value): ?string
    {
        return filled($value) ? substr($value, 0, 10) : null;
    }

    // What the browser names is looked up among the open organisation's own rows. Another organisation's is not found, like one
    // that never was (N2).

    private function numberOf(array $arguments): ChannelNumber
    {
        return ChannelNumber::query()->where('tenant_id', self::organisation()->getKey())->findOrFail((int) ($arguments['number'] ?? 0));
    }

    private function accountOf(array $arguments): WhatsappAccount
    {
        return WhatsappAccount::query()->where('tenant_id', self::organisation()->getKey())->findOrFail((int) ($arguments['account'] ?? 0));
    }

    private function connectionOf(array $arguments): WhatsappConnection
    {
        return WhatsappConnection::query()->where('tenant_id', self::organisation()->getKey())->whereNull('ended_at')
            ->findOrFail((int) ($arguments['connection'] ?? 0));
    }

    private function tokenOf(array $arguments): ChannelToken
    {
        return ChannelToken::query()->where('tenant_id', self::organisation()->getKey())->findOrFail((int) ($arguments['token'] ?? 0));
    }

    private function overview(): ChannelsOverview
    {
        return $this->overview ??= ChannelsOverview::ofOrganisation(self::organisation());
    }

    protected function forget(): void
    {
        $this->overview = null;
    }

    protected function appsOf(): ?Tenant
    {
        return self::organisation();
    }

    private static function organisation(): Tenant
    {
        return Filament::getTenant();
    }

    private static function person(): User
    {
        return Filament::auth()->user();
    }
}

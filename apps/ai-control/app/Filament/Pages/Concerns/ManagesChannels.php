<?php

namespace App\Filament\Pages\Concerns;

use App\Models\ChannelNumber;
use App\Models\ChannelToken;
use App\Models\MetaNumber;
use App\Models\Tenant;
use App\Models\User;
use App\Models\WhatsappAccount;
use App\Models\WhatsappConnection;
use App\Services\ChannelService;
use App\Services\MetaQuestionService;
use App\Services\SecretService;
use App\Support\AuditNames;
use App\Support\ChannelImpact;
use App\Support\ChannelsOverview;
use App\Support\Permission;
use Filament\Actions\Action;
use Filament\Facades\Filament;
use Filament\Forms\Components\Select;
use Filament\Forms\Components\TextInput;
use Filament\Schemas\Components\Component;
use Filament\Schemas\Components\Utilities\Get;
use Filament\Schemas\Components\Utilities\Set;
use Illuminate\Support\Facades\Gate;
use Livewire\Attributes\Locked;

/**
 * The acts on an organisation's numbers, WhatsApp accounts, connections and access tokens (PF-M4b, specs/022
 * contracts/channels-panel.md A; CM-M2, 023 A, C), for the pages where they are shown. Every act goes through a service, which
 * checks the person and the organisation again.
 */
trait ManagesChannels
{
    use ManagesMetaApps;

    /** 022 R6: until the page is left. */
    #[Locked]
    public bool $revokeInMeta = false;

    private ?ChannelsOverview $overview = null;

    public static function canAccess(): bool
    {
        return (bool) Filament::auth()->user()?->can(Permission::ChannelsManage->value);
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
            // A3. Beside a number of Meta's list the button names it, and the form starts with it.
            Action::make('add_number')
                ->label(__('Add number'))
                ->authorize(Permission::ChannelsManage->value)
                ->fillForm(fn (array $arguments): array => [
                    'timezone' => self::organisation()->timezone,
                    'account' => isset($arguments['account']) ? $this->accountOf($arguments)->getKey() : $this->onlyOption($this->overview()->accountOptions()),
                    'external_id' => $arguments['external_id'] ?? null,
                    'name' => $this->nameInMeta($arguments['account'] ?? null, $arguments['external_id'] ?? null),
                ])
                ->schema(fn (): array => [
                    self::accountField($options = $this->overview()->accountOptions())->live()
                        ->helperText($options === [] ? __('Connect the account first.') : null)
                        ->afterStateUpdated(fn (Set $set) => $set('external_id', null)),
                    Select::make('external_id')->label(__('Phone number'))->required()->native(false)->live()
                        ->options(fn (Get $get): array => $this->overview()->numberOptions(self::idOrNull($get('account'))))
                        ->helperText(__('Numbers that Meta lists and that are not here yet. Test the connection to read the list again.'))
                        ->afterStateUpdated(fn (Get $get, Set $set, ?string $state) => filled($get('name')) ? null
                            : $set('name', $this->nameInMeta($get('account'), $state))),
                    self::nameField(),
                    self::timezoneField(),
                ])
                ->action(fn (Action $action, array $data, ChannelService $channels) => $this->attempt($action,
                    fn () => $channels->addNumber(self::person(), self::organisation(), $data['name'], $data['external_id'], (int) $data['account'], $data['timezone']))),

            Action::make('edit_number')
                ->label(__('Edit'))
                ->authorize(Permission::ChannelsManage->value)
                ->fillForm(function (array $arguments): array {
                    $number = $this->numberOf($arguments);

                    return ['name' => $number->display_name, 'account' => $number->whatsapp_account_id, 'timezone' => $number->timezone];
                })
                ->schema(fn (array $arguments): array => [
                    self::nameField(),
                    self::accountField($this->overview()->accountsOf($this->numberOf($arguments))),
                    self::timezoneField(),
                ])
                ->action(fn (Action $action, array $arguments, array $data, ChannelService $channels) => $this->attempt($action,
                    fn () => $channels->changeNumber(self::person(), self::organisation(), $this->numberOf($arguments)->getKey(),
                        $data['name'], (int) $data['account'], $data['timezone']))),

            $status(Action::make('pause_number')->label(__('Pause')), 'pause',
                __('Nothing is sent from it any more. Customers\' messages keep arriving.')),
            $status(Action::make('resume_number')->label(__('Resume')), 'resume'),
            $status(Action::make('disconnect_number')->label(__('Disconnect'))->color('danger'), 'disconnect',
                __('It neither sends nor receives any more. Messages that customers write meanwhile are not shown here. Its conversations stay, and you can connect it again.')),
            $status(Action::make('reconnect_number')->label(__('Connect again')), 'connectAgain'),

            Action::make('switch_sending')
                ->label(fn (array $arguments): string => ($arguments['on'] ?? false) ? __('Switch on') : __('Switch off'))
                ->color(fn (array $arguments): string => ($arguments['on'] ?? false) ? 'primary' : 'danger')
                ->authorize(Permission::ChannelsManage->value)
                ->requiresConfirmation()
                ->modalHeading(fn (array $arguments): string => ($arguments['on'] ?? false) ? __('Send from this number?') : __('Stop sending from this number?'))
                ->modalDescription(fn (array $arguments): string => ($arguments['on'] ?? false)
                    ? __("Replies leave from now on, if WhatsApp's rules allow them.")
                    : __('Waiting replies are refused and not sent later. Customers\' messages keep arriving.'))
                ->action(fn (Action $action, array $arguments, ChannelService $channels) => $this->attempt($action,
                    fn () => $channels->switchSending(self::person(), self::organisation(), $this->numberOf($arguments)->getKey(), (bool) ($arguments['on'] ?? false)))),

            // FR-1510: the PIN is a secret field like the others (022 S).
            Action::make('register_number')
                ->label(__('Register this number'))
                ->authorize(Permission::ChannelsManage->value)
                ->modalHeading(__('Register this number with WhatsApp?'))
                ->modalDescription(__('If the number has two-step verification, enter its PIN. Otherwise choose a new one. Write it down: we use it once and cannot show it again.'))
                ->schema(fn (array $arguments): array => [
                    self::secretField(__('PIN'))->maxLength(6)->extraInputAttributes(['dir' => 'ltr', 'inputmode' => 'numeric'])
                        ->helperText(__(':count of 10 tries left', [
                            'count' => MetaQuestionService::tries(self::organisation()->getKey(), $this->numberOf($arguments)->getKey())['left'],
                        ])),
                ])
                ->action(fn (Action $action, array $arguments, array $data, MetaQuestionService $questions) => $this->attempt($action,
                    fn () => $questions->register(self::person(), self::organisation(), $this->numberOf($arguments)->getKey(), $data['value']),
                    __('Asking Meta…'))),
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
                    self::wabaField(),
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
                    self::wabaField()->disabled($this->accountOf($arguments)->isConfirmed()),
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

    /** @return list<Action> what a person asks of Meta, and what Meta's answer makes possible */
    private function questionActions(): array
    {
        return [
            Action::make('test_connection')
                ->label(__('Test connection'))
                ->authorize(Permission::ChannelsManage->value)
                ->action(fn (Action $action, array $arguments, MetaQuestionService $questions) => $this->attempt($action,
                    fn () => $questions->test(self::person(), self::organisation(), $this->connectionOf($arguments)->getKey()), __('Asking Meta…'))),

            Action::make('read_templates')
                ->label(__('Read the templates now'))
                ->authorize(Permission::ChannelsManage->value)
                ->action(fn (Action $action, array $arguments, MetaQuestionService $questions) => $this->attempt($action,
                    fn () => $questions->readTemplates(self::person(), self::organisation(), $this->connectionOf($arguments)->getKey()), __('Asking Meta…'))),

            // D-PF-161: for ever. The ID that the person has read is the button's, and the service connects no other one (022 A10).
            Action::make('connect_account')
                ->label(__('Connect this account'))
                ->authorize(Permission::ChannelsManage->value)
                ->requiresConfirmation()
                ->modalHeading(fn (array $arguments): string => __('Connect ":name" to :organisation for ever?', [
                    'name' => AuditNames::isolated($this->accountOf($arguments)->name), 'organisation' => AuditNames::isolated(self::organisation()->name),
                ]))
                ->modalDescription(fn (array $arguments): string => self::shownWabaId($arguments).' — '
                    .__('Its messages go to this organisation from now on. This cannot be undone here; the account can only be suspended.'))
                ->action(fn (Action $action, array $arguments, ChannelService $channels) => $this->attempt($action,
                    fn () => $channels->connectAccount(self::person(), self::organisation(), $this->accountOf($arguments)->getKey(), self::shownWabaId($arguments)))),

            Action::make('subscribe_again')
                ->label(__('Subscribe again'))
                ->authorize(Permission::ChannelsManage->value)
                ->requiresConfirmation()
                ->modalHeading(__('Ask Meta to deliver to us again?'))
                ->modalDescription(__('Somebody may have removed the app in Meta on purpose. Ask first if you are not sure.'))
                ->action(fn (Action $action, array $arguments, MetaQuestionService $questions) => $this->attempt($action,
                    fn () => $questions->subscribe(self::person(), self::organisation(), $this->connectionOf($arguments)->getKey()), __('Asking Meta…'))),
        ];
    }

    /** @return list<Action> a super admin's, on the page of the organisation that has the account */
    private function suspensionActions(): array
    {
        return [
            Action::make('suspend_account')
                ->label(__('Suspend'))
                ->color('danger')
                ->authorize('platform')
                ->requiresConfirmation()
                ->modalDescription(fn (array $arguments): string => __('The account neither receives nor sends until it is resumed: :list', [
                    'list' => ChannelImpact::ofAccount($this->accountForPlatform($arguments)),
                ]).' '.__('It stays with this organisation, and so does what it received. Messages that arrive meanwhile are kept, and come after you resume it.')
                    .' '.__('Replies that are written meanwhile are not sent, not even later. One that is being sent right now may still arrive.'))
                ->action(fn (Action $action, array $arguments, ChannelService $channels) => $this->attempt($action,
                    fn () => $channels->suspendAccount(self::person(), $this->accountForPlatform($arguments)))),

            Action::make('resume_account')
                ->label(__('Resume'))
                ->authorize('platform')
                ->requiresConfirmation()
                ->action(fn (Action $action, array $arguments, ChannelService $channels) => $this->attempt($action,
                    fn () => $channels->resumeAccount(self::person(), $this->accountForPlatform($arguments)))),
        ];
    }

    /** @return list<Action> */
    private function tokenActions(): array
    {
        return [
            Action::make('add_access_token')
                ->label(__('Add token'))
                ->authorize(Permission::ChannelsManage->value)
                ->modalDescription(__('Use a token of a System User. We ask Meta when it ends, and renew it before that.'))
                ->fillForm(fn (): array => ['app_id' => $this->onlyOption($this->overview()->appOptions())])
                ->schema(fn (): array => [
                    Select::make('app_id')->label(__('Meta app'))->required()->native(false)->options($this->overview()->appOptions()),
                    self::secretField(__('Access token')),
                ])
                ->action(fn (Action $action, array $data, ChannelService $channels) => $this->attempt($action,
                    fn () => $channels->addToken(self::person(), self::organisation(), (int) $data['app_id'], $data['value']))),

            Action::make('set_access_token')
                ->label(fn (array $arguments): string => ($arguments['replace'] ?? false) ? __('Replace') : __('Set a value'))
                ->modalHeading(__('Access token'))
                ->modalDescription(__('Use a token of a System User. We ask Meta when it ends, and renew it before that.'))
                ->authorize(Permission::ChannelsManage->value)
                ->schema([self::secretField(__('Access token'))])
                ->action(function (Action $action, array $arguments, array $data, SecretService $secrets): void {
                    $secret = $this->outcome($action,
                        fn () => $secrets->set(self::person(), self::organisation(), $this->tokenOf($arguments), $data['value']));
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

    /** @param array<int, string> $options */
    private static function accountField(array $options): Select
    {
        return Select::make('account')->label(__('WhatsApp account'))->required()->native(false)->options($options);
    }

    private static function timezoneField(): Select
    {
        return Select::make('timezone')->label(__('Time zone'))->required()->searchable()
            ->options(array_combine($zones = timezone_identifiers_list(), $zones));
    }

    /**
     * An app, and one of the access tokens for it. The tokens follow the choice of the app, so no secret may stand beside them (S2).
     *
     * @param  array<int, string>  $apps
     * @return list<Component>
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

    private static function wabaField(): TextInput
    {
        return self::metaIdField('waba_id', __('WABA ID'))->helperText(__('Meta calls it a Messaging account. Its ID is the WABA ID.'));
    }

    /** The name that Meta has verified for a number of its list, to start with. */
    private function nameInMeta(mixed $accountId, ?string $externalId): ?string
    {
        return $externalId === null || blank($accountId) ? null : MetaNumber::query()->where('tenant_id', self::organisation()->getKey())
            ->where('whatsapp_account_id', (int) $accountId)->where('external_id', $externalId)->value('verified_name');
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

    /** Whatever the browser names, nobody else reads the question of a super admin's act (022 N2). */
    private function accountForPlatform(array $arguments): WhatsappAccount
    {
        Gate::authorize('platform');

        return $this->accountOf($arguments);
    }

    private static function shownWabaId(array $arguments): string
    {
        return is_string($shown = $arguments['waba_id'] ?? null) ? $shown : '';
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

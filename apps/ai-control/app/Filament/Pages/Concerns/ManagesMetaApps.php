<?php

namespace App\Filament\Pages\Concerns;

use App\Models\MetaApp;
use App\Models\Tenant;
use App\Models\WebhookAddress;
use App\Models\WhatsappAccount;
use App\Services\ChannelService;
use App\Services\MetaAppService;
use App\Services\SecretService;
use App\Support\ChannelImpact;
use App\Support\Permission;
use Filament\Actions\Action;
use Filament\Facades\Filament;
use Filament\Forms\Components\Radio;
use Filament\Forms\Components\TextInput;
use Illuminate\Contracts\Support\Htmlable;
use Illuminate\Support\Facades\Gate;
use Illuminate\Support\HtmlString;

/**
 * The acts on a Meta app, its secrets and its addresses (PF-M4b, specs/022 contracts/channels-panel.md A): on Channels for an
 * organisation's own app, and on the platform's pages for a platform app. Which of the two is what `appsOf()` says; the
 * service checks the person and the owner again.
 */
trait ManagesMetaApps
{
    use HandlesSecrets;
    use HoldsRowActions;

    /** The organisation whose apps this page manages, or null for the platform's. */
    abstract protected function appsOf(): ?Tenant;

    private function appsAbility(): string
    {
        return $this->appsOf() === null ? 'platform' : Permission::ChannelsManage->value;
    }

    /** @return list<Action> */
    private function metaAppActions(): array
    {
        return [
            Action::make('rename_meta_app')
                ->label(__('Rename'))
                ->authorize($this->appsAbility())
                ->fillForm(fn (array $arguments): array => ['name' => $this->metaApp($arguments)->name])
                ->schema([self::nameField()])
                ->action(fn (Action $action, array $arguments, array $data, MetaAppService $apps) => $this->attempt($action,
                    fn () => $apps->rename(Filament::auth()->user(), $this->appsOf(), $this->metaApp($arguments), $data['name']))),

            Action::make('switch_meta_app')
                ->label(fn (array $arguments): string => ($arguments['on'] ?? false) ? __('Switch on') : __('Switch off'))
                ->color(fn (array $arguments): string => ($arguments['on'] ?? false) ? 'primary' : 'danger')
                ->authorize($this->appsAbility())
                ->requiresConfirmation()
                ->modalDescription(fn (array $arguments): ?Htmlable => ($arguments['on'] ?? false) ? null
                    : $this->notFoundQuestion(ChannelImpact::ofApp($this->metaApp($arguments)->getKey(), $this->appsOf()?->getKey())))
                ->action(fn (Action $action, array $arguments, MetaAppService $apps) => $this->attempt($action,
                    fn () => $apps->switch(Filament::auth()->user(), $this->appsOf(), $this->metaApp($arguments), (bool) ($arguments['on'] ?? false)))),

            Action::make('set_app_secret')
                ->label(fn (array $arguments): string => ($arguments['replace'] ?? false) ? __('Replace') : __('Set a value'))
                ->modalHeading(__('App secret'))
                ->authorize($this->appsAbility())
                ->schema(fn (array $arguments): array => [
                    self::secretField(__('App secret')),
                    // It has no answer at first: "it leaked" must be a decision (EC-6).
                    ...(($arguments['replace'] ?? false) ? [Radio::make('leaked')->label(__('Why is it replaced?'))->required()->options([
                        'no' => __('A normal change. The former secret is still accepted for receiving for 7 days.'),
                        'yes' => __('It leaked. The former secret stops at once.'),
                    ])] : []),
                ])
                ->action(fn (Action $action, array $arguments, array $data, SecretService $secrets) => $this->attempt($action,
                    fn () => $secrets->set(Filament::auth()->user(), $this->appsOf(), $this->metaApp($arguments), $data['value'],
                        leaked: isset($data['leaked']) ? $data['leaked'] === 'yes' : null))),

            Action::make('end_former_secret')
                ->label(__('End the former secret now'))
                ->color('danger')
                ->authorize($this->appsAbility())
                ->requiresConfirmation()
                ->action(fn (Action $action, array $arguments, SecretService $secrets) => $this->attempt($action,
                    fn () => $secrets->endFormer(Filament::auth()->user(), $this->appsOf(), $this->metaApp($arguments)))),

            Action::make('revoke_app_secret')
                ->label(__('Revoke'))
                ->color('danger')
                ->authorize($this->appsAbility())
                ->requiresConfirmation()
                ->modalDescription(fn (array $arguments): Htmlable => self::lines(__('Its addresses answer "not found" until a new secret is set. This stops: :list', [
                    'list' => ChannelImpact::ofApp($this->metaApp($arguments)->getKey(), $this->appsOf()?->getKey()),
                ])))
                ->action(fn (Action $action, array $arguments, SecretService $secrets) => $this->attempt($action,
                    fn () => $secrets->revoke(Filament::auth()->user(), $this->appsOf(), $this->metaApp($arguments)))),

            Action::make('make_verify_token')
                ->label(__('Make a new one'))
                ->authorize($this->appsAbility())
                ->requiresConfirmation()
                ->modalHeading(__('Verify token'))
                ->modalDescription(__('The token used so far stops at once. Meta needs the new one only when the address is entered there again.'))
                ->action(function (Action $action, array $arguments, SecretService $secrets): void {
                    $address = $this->webhookAddress($arguments);
                    $token = $this->outcome($action, fn () => $secrets->makeVerifyToken(Filament::auth()->user(), $this->appsOf(), $address));
                    $this->showVerifyToken($token, $address->url());
                }),

            Action::make('revoke_verify_token')
                ->label(__('Revoke'))
                ->color('danger')
                ->authorize($this->appsAbility())
                ->requiresConfirmation()
                ->modalDescription(fn (array $arguments): Htmlable => $this->notFoundQuestion(
                    ChannelImpact::ofAddress($this->webhookAddress($arguments)), __('The address answers "not found" until you make a new token.').' '))
                ->action(fn (Action $action, array $arguments, SecretService $secrets) => $this->attempt($action,
                    fn () => $secrets->revoke(Filament::auth()->user(), $this->appsOf(), $this->webhookAddress($arguments)))),

            Action::make('switch_webhook_address')
                ->label(fn (array $arguments): string => ($arguments['on'] ?? false) ? __('Switch on') : __('Switch off'))
                ->color(fn (array $arguments): string => ($arguments['on'] ?? false) ? 'primary' : 'danger')
                ->authorize($this->appsAbility())
                ->requiresConfirmation()
                ->modalDescription(fn (array $arguments): ?Htmlable => ($arguments['on'] ?? false) ? null
                    : $this->notFoundQuestion(ChannelImpact::ofAddress($this->webhookAddress($arguments))))
                ->action(fn (Action $action, array $arguments, MetaAppService $apps) => $this->attempt($action,
                    fn () => $apps->switchAddress(Filament::auth()->user(), $this->appsOf(), $this->webhookAddress($arguments), (bool) ($arguments['on'] ?? false)))),

            Action::make('look_for_owner_again')
                ->label(__('Look for the owner again'))
                ->authorize('platform')
                ->requiresConfirmation()
                ->modalDescription(function (array $arguments): string {
                    Gate::authorize('platform'); // U7: the count is a super admin's.

                    return __(':count deliveries with messages that belong to nobody are kept. Those whose account and number are registered by now go to their organisation, with the time the customer wrote them. The others stay.', [
                        'count' => $this->webhookAddress($arguments)->status?->unowned_kept ?? 0,
                    ]);
                })
                ->action(fn (Action $action, array $arguments, MetaAppService $apps) => $this->attempt($action,
                    fn () => $apps->requestRecheck(Filament::auth()->user(), $this->webhookAddress($arguments)))),
        ];
    }

    /** Adding an app is the same form for both; only the owner differs (A2). */
    private function addAppAction(Action $action): Action
    {
        return $action
            ->authorize($this->appsAbility())
            ->schema([
                self::nameField(),
                self::metaIdField('meta_app_id', __('App ID')),
                self::secretField(__('App secret')),
            ])
            ->action(function (Action $action, array $data, MetaAppService $apps): void {
                [$app, $token] = $this->outcome($action,
                    fn () => $apps->add(Filament::auth()->user(), $this->appsOf(), $data['name'], $data['meta_app_id'], $data['value']));
                $this->showVerifyToken($token, $app->mainAddress->url());
            });
    }

    /** @return list<Action> a super admin's, wherever an account is shown */
    private function confirmationActions(): array
    {
        return [
            Action::make('confirm_account')
                ->label(__('Confirm the account'))
                ->authorize('platform')
                ->requiresConfirmation()
                // A10: the ID that the person compares is the button's, and the service confirms no other one.
                ->modalDescription(fn (array $arguments): string => self::shownWabaId($arguments).' — '
                    .__("Compare the WABA ID with the one in :organisation's Meta business. From now on its messages go to this organisation.", [
                        'organisation' => $this->anyAccount($arguments)->tenant->name,
                    ]).' '.self::forEver())
                ->action(fn (Action $action, array $arguments, ChannelService $channels) => $this->attempt($action,
                    fn () => $channels->confirmAccount(Filament::auth()->user(), $this->anyAccount($arguments), self::shownWabaId($arguments)))),

            Action::make('suspend_account')
                ->label(__('Suspend'))
                ->color('danger')
                ->authorize('platform')
                ->requiresConfirmation()
                ->modalDescription(fn (array $arguments): string => __('The account neither receives nor sends until it is resumed: :list', [
                    'list' => ChannelImpact::ofAccount($this->anyAccount($arguments)),
                ]).' '.__('It stays with this organisation, and so does what it received. Messages that arrive meanwhile are kept, and come after you resume it.')
                    .' '.__('Replies that are written meanwhile are not sent, not even later. One that is being sent right now may still arrive.'))
                ->action(fn (Action $action, array $arguments, ChannelService $channels) => $this->attempt($action,
                    fn () => $channels->suspendAccount(Filament::auth()->user(), $this->anyAccount($arguments)))),

            Action::make('resume_account')
                ->label(__('Resume'))
                ->authorize('platform')
                ->requiresConfirmation()
                ->action(fn (Action $action, array $arguments, ChannelService $channels) => $this->attempt($action,
                    fn () => $channels->resumeAccount(Filament::auth()->user(), $this->anyAccount($arguments)))),
        ];
    }

    /** D-PF-161. */
    private static function forEver(): string
    {
        return __('This cannot be undone: the account stays with this organisation for good, and no other one can ever have it.');
    }

    private function notFoundQuestion(string $list, string $before = ''): Htmlable
    {
        return self::lines($before.__('Meta gets "not found" and tries again for up to 7 days. After that the messages are lost. This stops: :list', ['list' => $list]));
    }

    /** A list of several organisations has a line for each (`ChannelImpact`). */
    private static function lines(string $text): Htmlable
    {
        return new HtmlString(nl2br(e($text)));
    }

    private static function shownWabaId(array $arguments): string
    {
        return is_string($shown = $arguments['waba_id'] ?? null) ? $shown : '';
    }

    private static function nameField(): TextInput
    {
        return TextInput::make('name')->label(__('Name'))->required()->maxLength(80)->extraInputAttributes(['dir' => 'auto']);
    }

    private static function metaIdField(string $name, string $label): TextInput
    {
        return TextInput::make($name)->label($label)->required()->maxLength(40)->extraInputAttributes(['dir' => 'ltr', 'inputmode' => 'numeric']);
    }

    /** An app that this page manages. Any other is not found, like one that never was. */
    private function metaApp(array $arguments): MetaApp
    {
        return MetaApp::query()->where('owner_tenant_id', $this->appsOf()?->getKey())->findOrFail((int) ($arguments['app'] ?? 0));
    }

    private function webhookAddress(array $arguments): WebhookAddress
    {
        return WebhookAddress::query()->with(['app', 'status'])
            ->whereHas('app', fn ($query) => $query->where('owner_tenant_id', $this->appsOf()?->getKey()))
            ->findOrFail((int) ($arguments['address'] ?? 0));
    }

    /** A super admin may confirm an account of any organisation (A). Nobody else reads one, whatever the browser names (N2). */
    private function anyAccount(array $arguments): WhatsappAccount
    {
        Gate::authorize('platform');

        return WhatsappAccount::query()->with('tenant')->findOrFail((int) ($arguments['account'] ?? 0));
    }
}

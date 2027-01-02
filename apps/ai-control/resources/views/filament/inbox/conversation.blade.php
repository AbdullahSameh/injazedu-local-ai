{{-- CM-M3: one conversation with its customer (specs/024-cm-m3-unified-inbox/contracts/inbox-page.md C, K, M1). The script reads its marks. --}}
<div class="inbox-part" data-part="{{ $conversation }}" data-mark="{{ $mark }}" data-last="{{ $timeline?->last }}">
    @if ($customer === null)
        <header class="inbox-head">
            <button type="button" class="inbox-press inbox-back" wire:click="$parent.$set('conversation', null)" data-goes-back>{{ __('Back') }}</button>
        </header>
        <p class="inbox-empty">{{ __('This conversation is not here.') }}</p>
    @else
        {{-- Whether the customer stands beside it is the browser's business, so drawing it again changes nothing there. --}}
        <div class="inbox-sides" wire:ignore.self data-sides>
            <div class="inbox-main" wire:ignore.self data-main>
                <header class="inbox-head" data-above>
                    <button type="button" class="inbox-press inbox-back" wire:click="$parent.$set('conversation', null)" data-goes-back>{{ __('Back') }}</button>
                    <h2><bdi>{{ $customer->name }}</bdi></h2>
                    @if ($customer->holder !== null)
                        <span class="inbox-holder">{{ $customer->holder }}</span>
                    @endif
                    @if ($customer->resolved !== null)
                        <span class="inbox-quiet">{{ $customer->resolved }}</span>
                    @elseif (! $mayAct && $customer->state !== 'open')
                        <x-filament::badge size="sm" color="gray">{{ __(\App\Support\InboxList::STATES[$customer->state]) }}</x-filament::badge>
                    @endif
                    @if ($mayReply && $isFree)
                        <button type="button" class="inbox-press" data-takes>{{ __('Take') }}</button>
                    @endif
                    @if ($colleagues !== null)
                        <x-filament::dropdown class="inbox-gives" placement="bottom-start" max-height="min(20rem, 60dvh)" shift wire:key="gives">
                            <x-slot name="trigger">
                                <button type="button" class="inbox-press">{{ __('Assign to') }}</button>
                            </x-slot>
                            <x-filament::dropdown.list>
                                @foreach ($colleagues + ['' => null] as $id => $name)
                                    @php $isTheirs = $id === ($customer->holderId ?? ''); @endphp
                                    <x-filament::dropdown.list.item role="menuitemradio" :aria-checked="$isTheirs ? 'true' : 'false'" :data-gives="$id" wire:key="gives-{{ $id }}"
                                        :icon="$isTheirs ? \Filament\Support\Icons\Heroicon::Check : null">
                                        @if ($name === null) {{ __('Nobody') }} @else <bdi>{{ $name }}</bdi> @endif
                                    </x-filament::dropdown.list.item>
                                @endforeach
                            </x-filament::dropdown.list>
                        </x-filament::dropdown>
                    @endif
                    @if ($mayAct)
                        <div class="inbox-states" role="group" aria-label="{{ __('Status') }}">
                            @foreach (\App\Support\InboxList::STATES as $state => $name)
                                <button type="button" aria-pressed="{{ $state === $customer->state ? 'true' : 'false' }}" data-sets="{{ $state }}">{{ __($name) }}</button>
                            @endforeach
                        </div>
                    @endif
                    <button type="button" class="inbox-press inbox-opens-about" aria-expanded="false" aria-controls="inbox-about" wire:ignore.self data-opens-about>{{ __('Customer') }}</button>
                </header>

                <div class="inbox-reading">
                    <div class="inbox-scroll inbox-talk" role="region" aria-label="{{ __('Messages') }}" tabindex="0" data-talk>
                        @if ($timeline->hasEarlier)
                            <x-filament::button class="inbox-more" color="gray" size="sm" wire:click="showEarlier">{{ __('Show earlier') }}</x-filament::button>
                        @endif
                        <ol class="inbox-items" role="list">
                            @foreach ($timeline->items as $place => $item)
                                @php
                                    $before = $timeline->items[$place - 1] ?? null;
                                    $day = $item->at->toDateString();
                                @endphp
                                @if ($before !== null && $before->conversation !== $item->conversation)
                                    <li class="inbox-between inbox-border" wire:key="border-{{ $item->conversation }}">{{ __('Next conversation') }}</li>
                                @endif
                                @if ($before?->at->toDateString() !== $day || $before->conversation !== $item->conversation)
                                    <li class="inbox-between" wire:key="day-{{ $item->conversation }}-{{ $day }}">{{ \App\Support\InboxWords::day($tenant, $item->at) }}</li>
                                @endif
                                @include('filament.inbox.item', ['item' => $item, 'isHere' => $item->conversation === $customer->conversation])
                            @endforeach
                        </ol>
                    </div>
                    <button type="button" class="inbox-press inbox-below" wire:ignore data-below data-words="{{ __('New messages: :count') }}" hidden></button>
                </div>
                {{-- M3: only what is new is read out, not the whole conversation again. --}}
                <p class="fi-sr-only" aria-live="polite" wire:ignore data-says></p>
                {{-- E5: closed, the field gives way to the sentence, and stays only as long as something is typed in it. That holds for somebody too who may
                     not reply any more. Who never could sees nothing of it. --}}
                <div class="inbox-writing" @if ($whyNot !== null) data-closed @endif @if (! $mayReply) data-may-not @endif data-writing>
                    <p class="inbox-refused" role="alert" wire:ignore data-refused></p>
                    <div class="inbox-way">
                        @if ($way?->closed !== null || (! $mayReply && ! $mayAssign))
                            <p class="inbox-why" data-why>{{ \App\Support\InboxWords::refusal($whyNot) }}</p>
                        @else
                            @if ($customer->holderId !== null && ! $hasIt)
                                <p class="inbox-quiet" data-whose>{{ __(':name has this conversation.', ['name' => $customer->holder]) }}</p>
                            @elseif ($mayReply && $isFree)
                                <p class="inbox-quiet" data-whose>{{ __('Nobody has this conversation. Your first reply takes it.') }}</p>
                            @endif
                            @if ($mayAct)
                                {{-- E6: the browser counts, and at the end it shows the sentence behind it. --}}
                                @if ($way->isOpen && $way->closesAt !== null)
                                    <p class="inbox-quiet" data-left="{{ $way->closesAt->toIso8601String() }}" data-words="{{ __(':time left for free replies') }}"></p>
                                @endif
                                <p class="inbox-why" data-over @if ($way->isOpen) hidden @endif>{{ \App\Support\InboxWords::refusal('WINDOW') }}</p>
                            @endif
                        @endif
                        @if ($mayChooseTemplate)
                            <button type="button" class="inbox-press" data-opens-template>{{ __('Choose a template') }}</button>
                        @endif
                    </div>
                    @include('filament.inbox.field')
                </div>
            </div>

            @include('filament.inbox.customer', ['customer' => $customer, 'tenant' => $tenant])
            {{-- Files V1, M7: a picture, large. The script puts it here when somebody presses it, and takes it away again. --}}
            <dialog class="inbox-large" aria-label="{{ __('Picture') }}" wire:ignore data-large>
                <button type="button" class="inbox-press" data-closes-large>{{ __('Close') }}</button>
            </dialog>
        </div>
    @endif
</div>

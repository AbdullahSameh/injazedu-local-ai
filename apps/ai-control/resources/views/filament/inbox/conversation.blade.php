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
                    @elseif (! $mayReply && $customer->state !== 'open')
                        <x-filament::badge size="sm" color="gray">{{ __(\App\Support\InboxList::STATES[$customer->state]) }}</x-filament::badge>
                    @endif
                    @if ($mayReply)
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
                                @include('filament.inbox.item', ['item' => $item, 'canBeAnswered' => $mayReply && $item->form === 'customer' && $item->conversation === $customer->conversation])
                            @endforeach
                        </ol>
                    </div>
                    <button type="button" class="inbox-press inbox-below" wire:ignore data-below data-words="{{ __('New messages: :count') }}" hidden></button>
                </div>
                {{-- M3: only what is new is read out, not the whole conversation again. --}}
                <p class="fi-sr-only" aria-live="polite" wire:ignore data-says></p>
                @if ($mayReply)
                    @include('filament.inbox.field')
                @endif
            </div>

            @include('filament.inbox.customer', ['customer' => $customer, 'tenant' => $tenant])
        </div>
    @endif
</div>

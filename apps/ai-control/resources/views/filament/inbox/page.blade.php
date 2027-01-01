{{-- CM-M3: the inbox (specs/024-cm-m3-unified-inbox/contracts/inbox-page.md P, F, M). Its colours and its parts are in public/css/inbox.css. --}}
<x-filament-panels::page>
    @assets
        <link rel="stylesheet" href="{{ asset('css/inbox.css') }}?v={{ substr(hash_file('xxh128', public_path('css/inbox.css')), 0, 12) }}">
        <script src="{{ asset('js/inbox.js') }}?v={{ substr(hash_file('xxh128', public_path('js/inbox.js')), 0, 12) }}" defer></script>
    @endassets

    <div @class(['inbox', 'inbox-is-open' => $chosen !== null]) data-inbox data-conversation="{{ $chosen }}">
        {{-- Above both parts, because on a phone only one of them is seen. --}}
        <div class="inbox-notices" wire:ignore>
            <p role="status" data-stale hidden>{{ __('Not up to date. Trying again…') }}</p>
            <p role="alert" data-ended hidden>{{ __('You are signed out, or may no longer see this. Copy your text before you leave.') }}</p>
        </div>

        <section class="inbox-list" aria-label="{{ __('Inbox') }}">
            {{-- The script writes into this part, so drawing the page again leaves it alone. --}}
            <header class="inbox-head" wire:ignore data-news="{{ route('filament.admin.inbox.news', ['tenant' => filament()->getTenant()]) }}"
                data-list="{{ $pulse?->list }}" data-now="{{ now()->getTimestampMs() }}" data-locale="{{ app()->getLocale() }}">
                <h1>{{ __('Inbox') }}</h1>
                <span class="inbox-new" role="status" data-new="{{ $pulse?->new }}" data-words="{{ __('New messages: :count') }}"></span>
            </header>

            <x-filament::tabs :label="__('Inbox')">
                @foreach (\App\Support\InboxList::TABS as $key => $name)
                    <x-filament::tabs.item :active="$list->tab === $key" wire:click="$set('tab', '{{ $key }}')" :badge="$counts[$key]" :data-tab="$key">
                        {{ __($name) }}
                    </x-filament::tabs.item>
                @endforeach
            </x-filament::tabs>

            <div class="inbox-filters">
                <x-filament::input.wrapper>
                    <x-filament::input.select wire:model.live="state" :aria-label="__('Status')">
                        @foreach (\App\Support\InboxList::STATES as $key => $name)
                            <option value="{{ $key }}">{{ __($name) }}</option>
                        @endforeach
                    </x-filament::input.select>
                </x-filament::input.wrapper>
                <x-filament::input.wrapper>
                    <x-filament::input.select wire:model.live="label" :aria-label="__('Labels')">
                        <option value="">{{ __('All labels') }}</option>
                        @foreach ($list->labels as $id => $name)
                            <option value="{{ $id }}">{{ $name }}</option>
                        @endforeach
                    </x-filament::input.select>
                </x-filament::input.wrapper>
                @if ($list->hasSeveralNumbers())
                    <x-filament::input.wrapper>
                        <x-filament::input.select wire:model.live="number" :aria-label="__('Numbers')">
                            <option value="">{{ __('All numbers') }}</option>
                            @foreach ($list->numbers as $id => $channel)
                                <option value="{{ $id }}">{{ $channel->display_name }}</option>
                            @endforeach
                        </x-filament::input.select>
                    </x-filament::input.wrapper>
                @endif
            </div>

            <div class="inbox-scroll" data-scroll>
                <ul class="inbox-rows" role="list">
                    @foreach ($rows as $row)
                        <li wire:key="row-{{ $row->id }}">
                            @include('filament.inbox.row', ['row' => $row, 'isChosen' => $row->id === $chosen, 'withHolder' => $list->tab === 'all'])
                        </li>
                    @endforeach
                </ul>
                @foreach ($empty as $sentence)
                    <p class="inbox-empty">{{ $sentence }}</p>
                @endforeach
                @if ($hasMore)
                    <x-filament::button class="inbox-more" color="gray" size="sm" wire:click="showMore">{{ __('Show more') }}</x-filament::button>
                @endif
            </div>
        </section>

        <section class="inbox-conversation">
            @if ($chosen === null)
                <p class="inbox-empty">{{ __('Choose a conversation.') }}</p>
            @else
                @livewire(\App\Livewire\InboxConversation::class, ['conversation' => $chosen], key("conversation-{$chosen}"))
            @endif
        </section>
    </div>
</x-filament-panels::page>

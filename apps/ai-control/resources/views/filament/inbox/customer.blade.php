{{-- CM-M3 K: the customer beside the conversation. It only shows; what may be changed comes with its own tasks (T1747). --}}
<aside class="inbox-about" id="inbox-about" aria-label="{{ __('Customer') }}" data-about>
    <button type="button" class="inbox-press inbox-closes-about" data-closes-about>{{ __('Close') }}</button>
    <h3><bdi>{{ $customer->name }}</bdi></h3>
    @if ($customer->phone !== null)
        <p class="inbox-phone">
            <bdi dir="ltr">{{ $customer->phone }}</bdi>
            <button type="button" class="inbox-press" wire:ignore wire:key="copy-{{ $customer->phone }}" data-copy="{{ $customer->phone }}" data-word="{{ __('Copy') }}"
                data-copied="{{ __('Copied') }}">{{ __('Copy') }}</button>
        </p>
    @else
        <p class="inbox-quiet">{{ __('WhatsApp gave no number') }}</p>
    @endif
    @foreach ($customer->stops as $stop)
        <p class="inbox-stop" data-stop><strong>{{ $stop['what'] }}</strong> <span>{{ $stop['how'] }}</span></p>
    @endforeach
    @if ($customer->labels)
        <p class="inbox-labels">
            <span class="fi-sr-only">{{ __('Labels') }}:</span>
            @foreach ($customer->labels as $label)
                <bdi class="inbox-label inbox-label-{{ $label->color }}">{{ $label->name }}</bdi>
            @endforeach
        </p>
    @endif
    <p>{{ __('Wrote to: :number', ['number' => \App\Support\AuditNames::isolated($customer->number)]) }}</p>
    <p>{{ __('Customer since :date', ['date' => \App\Support\InboxWords::day($tenant, $customer->since)]) }}</p>
    @if ($customer->former)
        <p>{{ __('Earlier conversations: :count', ['count' => count($customer->former)]) }}</p>
    @endif
    @if ($customer->twin !== null)
        <p class="inbox-twin">
            {{ __('Another customer had the same phone number. It may be a different person.') }}
            <a class="inbox-press" href="{{ \App\Filament\Pages\Inbox::getUrl(['conversation' => $customer->twin]) }}"
                wire:click.prevent="$parent.$set('conversation', '{{ $customer->twin }}')" data-twin><bdi>{{ $customer->twinName }}</bdi></a>
        </p>
    @endif
</aside>

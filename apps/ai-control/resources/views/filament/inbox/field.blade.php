{{-- CM-M3 E: where somebody writes. The text is the browser's until Send (D-CM-94): the script fills this part, and drawing the conversation again leaves it alone. --}}
<form class="inbox-field" wire:ignore data-field data-no-answer="{{ __('No answer came. Your text is still here. Press Send again: it will not be sent twice.') }}">
    <p class="inbox-refused" role="alert" data-refused></p>
    <p class="inbox-answering" data-answering hidden>
        <span class="inbox-answers" dir="auto" data-words="{{ __('Answering: :text') }}"></span>
        <button type="button" class="inbox-press" data-answers-nothing>{{ __('Close') }}</button>
    </p>
    <textarea rows="2" dir="auto" autocomplete="off" aria-label="{{ __('Reply') }}" aria-describedby="inbox-keys" placeholder="{{ __('Write a reply…') }}"
        data-most="{{ \App\Services\ReplyService::MOST_CHARACTERS }}" data-typed></textarea>
    <p class="inbox-field-foot">
        <span class="inbox-quiet" id="inbox-keys">{{ __('Ctrl or ⌘ with Enter sends.') }}</span>
        <span class="inbox-count" dir="ltr" data-count></span>
        <button type="button" class="inbox-press" data-copy="" data-copies-typed data-word="{{ __('Copy text') }}" data-copied="{{ __('Copied') }}" hidden>{{ __('Copy text') }}</button>
        <x-filament::button type="submit" size="sm" data-sends>{{ __('Send') }}</x-filament::button>
    </p>
</form>

// Buttons marked data-show-password="<input id>" switch that password between hidden and readable.
document.querySelectorAll('[data-show-password]').forEach(function(button) {
    var input = document.getElementById(button.dataset.showPassword);
    var label = button.querySelector('[data-show-password-label]');
    button.addEventListener('click', function() {
        var reveal = input.type === 'password';
        input.type = reveal ? 'text' : 'password';
        label.textContent = reveal ? 'Hide' : 'Show';
    });
});

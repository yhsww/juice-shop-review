from django import forms
from django.contrib.auth.forms import UserCreationForm

from review.models import Evaluation, User


# Critério de cada veredito, mostrado ao lado das opções e no guia "Como avaliar".
# O mesmo texto para os dois avaliadores reduz divergências por interpretação.
VERDICT_GUIDE = {
    Evaluation.Verdict.CONFORME: "A documentação descreve fielmente o que a evidência mostra.",
    Evaluation.Verdict.RESSALVAS: "Fiel no essencial, mas com imprecisão, omissão ou redação a ajustar.",
    Evaluation.Verdict.NAO_CONFORME: "Afirma algo que a evidência não sustenta, ou contradiz/omite o resultado.",
}


class EvaluationForm(forms.Form):
    verdict = forms.ChoiceField(
        label="Veredito",
        choices=Evaluation.Verdict.choices,
        widget=forms.RadioSelect,
    )
    comment = forms.CharField(
        label="Comentário geral",
        required=False,
        widget=forms.Textarea(attrs={"rows": 5}),
        max_length=10000,
    )

    def __init__(self, *args, step_numbers=(), **kwargs):
        super().__init__(*args, **kwargs)
        self.step_numbers = list(step_numbers)
        for number in self.step_numbers:
            self.fields[f"step_{number}"] = forms.CharField(
                label=f"Passo {number}",
                required=False,
                widget=forms.Textarea(attrs={"rows": 2}),
                max_length=4000,
            )

    def step_comments(self) -> dict[str, str]:
        return {
            number: self.cleaned_data[f"step_{number}"].strip()
            for number in self.step_numbers
            if self.cleaned_data.get(f"step_{number}", "").strip()
        }


class InviteSignupForm(UserCreationForm):
    """Cadastro pelo convite: a própria pessoa escolhe usuário, nome e senha."""

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("username", "first_name")
        labels = {"username": "Nome de usuário", "first_name": "Seu nome (aparece no topo das telas)"}

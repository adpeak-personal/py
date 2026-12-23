"""Disabled network controls retained for import compatibility."""


def command(*args):
    raise RuntimeError("n_test에서는 테더링 명령을 사용할 수 없습니다.")


def check_route():
    return False


def public_ip():
    raise OSError("n_test에서는 공인 IP를 조회하지 않습니다.")


class Tether:
    def __init__(self, say, stop):
        self.say = say
        self.stop = stop

    def shell(self, *args):
        return command(*args)

    def ready(self):
        return False

    def cycle(self):
        return command()

    def renew(self):
        return command()
